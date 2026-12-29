import threading

from mcdreforged.api.decorator import new_thread

from soft_exit.types import BossbarState

from . import state


@new_thread("Hide-Bar")
def hide_bar_thread(event: threading.Event, delay: float = 60.0 * 15):
    """
    倒计时结束后隐藏 bossbar
    """

    logger = state.logger

    event.wait(delay)
    if not event.is_set():
        # 隐藏 bar 并同步状态机
        if state.bossbar is not None:
            state.bossbar.set_state(BossbarState.Hide)
        if logger is not None:
            logger.info("Hided bossbar!")
    else:
        if logger is not None:
            logger.info("Hide Bar exited by event!")
