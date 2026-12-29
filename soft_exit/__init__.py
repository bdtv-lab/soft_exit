import mcdreforged as mcdr
from mcdreforged.api.decorator import new_thread
from mcdreforged.api.rcon import RconConnection
from mcdreforged.mcdr_server import MCDReforgedServer

from soft_exit.types import BossbarState

from . import state
from .bossbar import RemoteBossbar, show_all_bar
from .config import load_or_init_config
from .hook import hijack
from .utils import (
    close_hide_bar_thread,
    send_hide_bar_thread,
    transfer_everyone_to_tmp_server_or_kick,
)

RCON_CONNECT_TIMEOUT = 3
RCON_RW_TIMEOUT = 5


@new_thread("SoftExit-Init")
def _init_bossbar_async(bossbar: RemoteBossbar):
    bossbar.init_remote()


def on_stop_requested(self: MCDReforgedServer, forced: bool = False) -> bool:
    """
    当服务器触发 stop 函数时，进入此 head hook 函数
    """

    self.logger.info("hello there, i want to stop it!")
    origin_stop = state.origin_stop
    if not self.is_server_running():
        self.logger.info("but it's not running!")
        return origin_stop(forced) if origin_stop is not None else False

    if state.enable and state.bossbar is not None:
        # 取消上一次启动残留的定时隐藏线程，避免在本次关服/同步期间误隐藏 Bossbar
        close_hide_bar_thread()
        transfer_everyone_to_tmp_server_or_kick(self.basic_server_interface)
        state.is_waiting_for_up = True
        state.bossbar.set_state(BossbarState.Closing)

    return origin_stop(forced) if origin_stop is not None else False


def on_server_stop(server: mcdr.PluginServerInterface, server_return_code: int):
    """
    服务器停止后，此回调函数触发
    """

    if server_return_code != 0:
        server.logger.info("Is it a server crash?")
    if not state.is_waiting_for_up:
        return
    if state.enable and state.bossbar is not None:
        state.bossbar.set_state(BossbarState.Custom)


def on_server_start(server: mcdr.PluginServerInterface):
    """
    服务器启动时，此回调函数触发
    """

    if not state.is_waiting_for_up:
        return
    if state.enable and state.bossbar is not None:
        state.bossbar.set_state(BossbarState.Starting)
        send_hide_bar_thread()


def on_server_startup(server: mcdr.PluginServerInterface):
    """
    服务器启动成功时，此回调函数触发
    """

    if not state.is_waiting_for_up:
        return
    if state.enable and state.bossbar is not None:
        state.bossbar.set_state(BossbarState.Started)
    state.is_waiting_for_up = False


def on_player_joined(server: mcdr.PluginServerInterface, player: str, info: mcdr.Info):
    """
    玩家加入时，此回调函数触发
    """

    show_all_bar(server, player)  # type: ignore


def on_load(server: mcdr.PluginServerInterface, prev_module):
    state.logger = server.logger
    state.is_waiting_for_up = False
    logger = state.logger

    # 加载配置文件
    config = load_or_init_config(server)
    state.tmp_server_slug = config["tmp_server_slug"]

    state.enable = config["enable"]
    if state.enable:
        # 初始化独立超时的 RCON，并在后台初始化远端 Bossbar，避免临时服不可达阻塞 on_load
        server_rcon = RconConnection(
            config["tmp_server_rcon_host"],
            config["tmp_server_rcon_port"],
            config["tmp_server_rcon_password"],
            logger=logger,
        )
        server_rcon.CONNECT_TIMEOUT_SEC = RCON_CONNECT_TIMEOUT
        server_rcon.READ_WRITE_TIMEOUT_SEC = RCON_RW_TIMEOUT
        state.bossbar = RemoteBossbar(server_rcon)
        _init_bossbar_async(state.bossbar)
    else:
        state.bossbar = None

    # 注入停止信号
    state.origin_stop = hijack(server._mcdr_server, "stop", on_stop_requested)
    logger.info("hooked server.stop")


def on_unload(server: mcdr.PluginServerInterface):
    logger = state.logger or server.logger

    if state.origin_stop is not None:
        server._mcdr_server.stop = state.origin_stop
        state.origin_stop = None

    close_hide_bar_thread()
    if state.enable and state.bossbar is not None:
        state.bossbar.set_visible(False)
        state.bossbar.close()
    state.bossbar = None
    state.is_waiting_for_up = False
    state.enable = False
    logger.info("unhooked server.stop")
