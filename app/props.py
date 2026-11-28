"""Схемы игровых свойств с подсказками для форм панели."""

COMMON = {
    "max-players": {"type": "int", "label": "Максимум игроков", "help": "Сколько игроков одновременно может быть на сервере.", "min": 1, "max": 100},
    "gamemode": {"type": "choice", "label": "Режим игры", "choices": ["survival", "creative", "adventure"], "help": "Правила по умолчанию для новых игроков."},
    "difficulty": {"type": "choice", "label": "Сложность", "choices": ["peaceful", "easy", "normal", "hard"], "help": "Влияет на мобов, голод и урон."},
    "online-mode": {"type": "bool", "label": "Требовать вход через Microsoft", "help": "Включено — сервер проверяет аккаунт Xbox Live и не пускает без лицензии. Выключите, если играете на нелицензионных клиентах."},
}

BEDROCK = {
    "level-name": {"type": "str", "label": "Папка мира", "help": "Каталог сохранения мира внутри сервера."},
    "allow-cheats": {"type": "bool", "label": "Разрешить читы", "help": "Команды вида /gamemode и /give для операторов и всех игроков."},
    "allow-list": {"type": "bool", "label": "Только по списку", "help": "Пускать только игроков из allowlist."},
    "player-idle-timeout": {"type": "int", "label": "Простой, минут", "help": "0 — не выкидывать AFK-игроков.", "min": 0, "max": 1440},
    "view-distance": {"type": "int", "label": "Дальность прорисовки", "help": "Больше — красивее и тяжелее для сервера.", "min": 4, "max": 96},
    "tick-distance": {"type": "int", "label": "Дальность симуляции", "help": "Насколько далеко живут мобы и растут растения.", "min": 4, "max": 12},
    "server-port": {"type": "int", "label": "Порт сервера", "help": "Сигнальный TCP-порт NetherNet. По умолчанию 19132.", "min": 1, "max": 65535},
    "server-udp-ports": {"type": "str", "label": "UDP-порты игроков", "help": "Порты геймплея NetherNet: один порт (19132) или диапазон (19132-19142). Должны быть проброшены на роутере."},
    "default-player-permission-level": {"type": "choice", "label": "Права по умолчанию", "choices": ["visitor", "member", "operator"], "help": "Что может новый игрок."},
    "texturepack-required": {"type": "bool", "label": "Требовать текстурпак", "help": "Игрок без пака не сможет зайти."},
    "force-gamemode": {"type": "bool", "label": "Принудительный режим", "help": "Сбрасывать режим игрока при входе к серверному."},
}

JAVA = {
    "motd": {"type": "str", "label": "Описание в списке", "help": "Строка, которую видят игроки в списке серверов."},
    "level-name": {"type": "str", "label": "Папка мира", "help": "Каталог мира внутри сервера."},
    "white-list": {"type": "bool", "label": "Только по списку", "help": "Пускать только игроков из whitelist."},
    "pvp": {"type": "bool", "label": "PvP", "help": "Могут ли игроки ранить друг друга."},
    "hardcore": {"type": "bool", "label": "Хардкор", "help": "Одна смерть — бан навсегда."},
    "spawn-protection": {"type": "int", "label": "Защита спавна", "help": "Радиус в блоках вокруг спавна.", "min": 0, "max": 512},
    "view-distance": {"type": "int", "label": "Дальность прорисовки", "help": "Больше — тяжелее для сервера.", "min": 4, "max": 32},
    "simulation-distance": {"type": "int", "label": "Дальность симуляции", "help": "Мобы и механизмы вне радиуса спят.", "min": 4, "max": 32},
    "server-port": {"type": "int", "label": "Порт сервера", "help": "По умолчанию 25565 (TCP).", "min": 1, "max": 65535},
    "enable-rcon": {"type": "bool", "label": "RCON", "help": "Удалённая консоль; панель использует её для команд."},
    "rcon.password": {"type": "str", "label": "Пароль RCON", "help": "Секрет для доступа к консоли сервера."},
    "spawn-monsters": {"type": "bool", "label": "Монстры", "help": "Спавнить враждебных мобов."},
    "allow-flight": {"type": "bool", "label": "Разрешить полёт", "help": "Иначе сервер кикает летающих без элитр."},
}


def schema(engine: str):
    common = dict(COMMON)
    specific = dict(BEDROCK if engine == "bedrock" else JAVA)
    merged = {**common, **specific}
    return [{"key": k, **v} for k, v in merged.items()]


def coerce(value, spec):
    t = spec.get("type")
    if t == "bool":
        return "true" if str(value).lower() in ("1", "true", "on", "yes") else "false"
    if t == "int":
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{spec.get('label', 'значение')}: нужно число")
        if "min" in spec and n < spec["min"]:
            raise ValueError(f"{spec.get('label')}: минимум {spec['min']}")
        if "max" in spec and n > spec["max"]:
            raise ValueError(f"{spec.get('label')}: максимум {spec['max']}")
        return str(n)
    if t == "choice":
        if str(value) not in spec.get("choices", []):
            raise ValueError(f"{spec.get('label')}: допустимо {', '.join(spec['choices'])}")
        return str(value)
    return str(value)
