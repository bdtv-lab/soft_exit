from typing import cast

import mcdreforged as mcdr

from .types import Config

CONFIG_FILE = "config.json"

DEFAULT_CONFIG: Config = {
    "enable": False,
    "tmp_server_slug": "my-server",
    "tmp_server_rcon_host": "127.0.0.1",
    "tmp_server_rcon_port": 25575,
    "tmp_server_rcon_password": "",
}


def load_or_init_config(server: mcdr.PluginServerInterface) -> Config:
    """
    通过 MCDR 内置配置加载器读取或初始化配置文件

    文件不存在时自动以 UTF-8 生成默认配置并补齐缺失字段；
    若配置文件存在但 JSON 语法损坏，则抛出异常而不覆盖原文件
    """

    conf = server.load_config_simple(
        CONFIG_FILE,
        dict(DEFAULT_CONFIG),
        failure_policy="raise",
    )
    return cast(Config, conf)
