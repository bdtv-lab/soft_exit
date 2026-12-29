import json
import threading

import mcdreforged as mcdr
from mcdreforged.api.decorator import new_thread
from mcdreforged.api.rcon import RconConnection

from bdtv_node import state as node_state
from bdtv_node.utils import try_get_servers
from soft_exit.types import BossbarState

from . import state

TEXT_JSON_FORMAT = mcdr.RTextJsonFormat.V_1_21_5


def bar_id(slug: str) -> str:
    """
    返回由 slug 生成的 Bossbar ID
    """

    return f"minecraft:{slug}-server-status"


def show_bar(server: mcdr.ServerInterface, id: str, target: str):
    """
    为特定目标启动特定 ID 的 Bossbar，不会设置可见性
    """

    server.execute(f"/bossbar set {id} players {target}")


@new_thread("Show-All-Bar")
def show_all_bar(server: mcdr.ServerInterface, target: str):
    """
    为目标启用本服务器的 Bossbar，不会设置可见性
    """

    if not server.is_server_running():
        return
    if servers := try_get_servers(server):
        for slug in servers:
            show_bar(server, bar_id(slug), target)


class RemoteBossbar:
    """
    封装了自动重连 RCON 的 Bossbar 状态机
    """

    def __init__(self, rcon: RconConnection) -> None:
        self.logger = state.logger
        self._lock = threading.RLock()
        self._closed = False
        self._initialized = False

        self.NICKNAME = node_state.server_data["nickname"]
        self.SLUG = node_state.server_data["slug"]
        self.NAME = f"{self.NICKNAME}启动状态"
        self.ID = bar_id(self.SLUG)

        self.rcon = rcon
        self.state = BossbarState.Hide

    def init_remote(self) -> None:
        """
        向远端临时服务器注册并初始化隐藏当前 Bossbar（可安全重复调用）
        """

        with self._lock:
            if self._closed:
                return
            if not self._ensure_initialized():
                return
            if self.state == BossbarState.Hide:
                self.set_visible(False)

    def _ensure_initialized(self) -> bool:
        if self._initialized:
            return True
        name_json = json.dumps(self.NAME, ensure_ascii=False)
        res = self._exec_raw(f"/bossbar add {self.ID} {name_json}")
        if res is not None:
            self._initialized = True
            return True
        return False

    def set_state(self, new_state: BossbarState):
        """
        改变 Bossbar 的状态
        """

        with self._lock:
            self.state = new_state
            if self._closed:
                return
            if not self._ensure_initialized():
                return

            match self.state:
                case BossbarState.Hide:
                    # 隐藏 BossBar
                    self.set_visible(False)
                case BossbarState.Closing:
                    # 显示关闭 BossBar
                    if self.set_max(125) is None:
                        return
                    if self.set_value(0) is None:
                        return
                    if self.set_name(f"{self.NICKNAME}关闭中") is None:
                        return
                    self.set_visible(True)
                case BossbarState.Custom:
                    # 交给自定义 bossbar 显示者看
                    if self.set_value(0) is None:
                        return
                    self.set_name(f"等待{self.NICKNAME}启动")
                case BossbarState.Starting:
                    if self.set_value(100) is None:
                        return
                    self.set_name(f"{self.NICKNAME}启动中")
                case BossbarState.Started:
                    if self.set_value(125) is None:
                        return
                    if self.set_name(f"{self.NICKNAME}启动完毕") is None:
                        return
                    self.sync_finished_message()

    def sync_finished_message(self):
        """
        广播服务器同步完毕的消息，并提供内嵌的 !!goto 命令
        """

        goto_command = f"!!goto {self.SLUG}"
        rtext = mcdr.RTextList(
            mcdr.RText(
                f"{self.NICKNAME}已启动，输入或者点击",
                color=mcdr.RColor.green,
            ),
            mcdr.RText(goto_command, color=mcdr.RColor.aqua)
            .c(mcdr.RAction.suggest_command, goto_command)
            .h(f"前往{self.NICKNAME}"),
            mcdr.RText("进入。", color=mcdr.RColor.green),
        )

        component = rtext.to_json_str(json_format=TEXT_JSON_FORMAT)
        self.exec(f"execute at @p run tellraw @a {component}")

    def close(self):
        """
        关闭内部维护的 RCON
        """

        with self._lock:
            self._closed = True
            try:
                self.rcon.disconnect()
            except Exception:
                pass

    def _exec_raw(self, cmd: str) -> str | None:
        with self._lock:
            if self._closed:
                return None

            if self.rcon.socket is None:
                try:
                    if not self.rcon.connect():
                        if self.logger is not None:
                            self.logger.error("failed to authenticate RCON connection")
                        return None
                except OSError as e:
                    if self.logger is not None:
                        self.logger.error(f"failed to connect RCON: {e}")
                    return None

            try:
                if self.logger is not None:
                    self.logger.info(f"sending! {cmd}")
                return self.rcon.send_command(cmd)
            except OSError as e:
                if self.logger is not None:
                    self.logger.error(f"failed to send: {e}")
                return None

    def exec(self, cmd: str) -> str | None:
        """
        通过 RCON 执行任意命令
        """

        return self._exec_raw(cmd)

    def exec_bossbar(self, followed_cmd: str) -> str | None:
        """
        通过 RCON 执行 Bossbar 命令
        """

        return self._exec_raw(f"/bossbar {followed_cmd}")

    def set(self, followed_cmd: str) -> str | None:
        """
        执行 Bossbar 修改命令
        """

        with self._lock:
            if self._closed:
                return None
            if not self._ensure_initialized():
                return None
            return self.exec_bossbar(f"set {self.ID} {followed_cmd}")

    def set_name(self, name: str) -> str | None:
        """
        Bossbar 修改标题
        """

        return self.set(f"name {json.dumps(name, ensure_ascii=False)}")

    def set_visible(self, visible: bool) -> str | None:
        """
        Bossbar 修改可见性
        """

        return self.set(f"visible {'true' if visible else 'false'}")

    def set_max(self, max: int) -> str | None:
        """
        Bossbar 修改最大值
        """

        return self.set(f"max {max}")

    def set_value(self, value: int) -> str | None:
        """
        Bossbar 修改数值
        """

        return self.set(f"value {value}")
