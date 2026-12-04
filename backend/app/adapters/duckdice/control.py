"""DuckDice's control buttons: CryptoGames', as duckctl has the same commands as cgctl.

Only the version text names the ctl. Faucet mode is set in the bot's wizard, not here; while it
is on, the bot refuses a second lane itself.
"""

from dataclasses import replace

from app.adapters.base import ControlAction
from app.adapters.cryptogames.control import ACTIONS as CRYPTOGAMES_ACTIONS


def _duckdice(name: str, action: ControlAction) -> ControlAction:
    if name == "version":
        return replace(action, effect="Shows the bot and duckctl versions. Changes nothing.")
    return action


ACTIONS: dict[str, ControlAction] = {
    name: _duckdice(name, action) for name, action in CRYPTOGAMES_ACTIONS.items()
}
