"""CryptoGames' control buttons: WolfBet's, as cgctl has them.

cgctl pauses, resumes and reloads like wolfctl, and its benchmark times read-only balance
calls, so those keep WolfBet's bodies. Its export writes one session, so it needs one; its
backtest takes only the flags `cryptogames.py --backtest` reads and prints text; its update
has no branch switch. These three take goated's bodies, which say the same.
"""

from dataclasses import replace

from app.adapters.base import ControlAction
from app.adapters.goated.control import GoatedBacktestArgs, GoatedExportArgs
from app.adapters.wolfbet.control import ACTIONS as WOLFBET_ACTIONS
from app.adapters.wolfbet.control import NoArgs


def _cryptogames(name: str, action: ControlAction) -> ControlAction:
    if name == "export":
        return replace(action, body=GoatedExportArgs)
    if name == "backtest":
        return replace(action, body=GoatedBacktestArgs)
    if name == "update":
        return replace(
            action,
            body=NoArgs,
            effect="The bot pulls the latest code and reinstalls. Each lane restarts on it when "
            "its session ends, so betting goes on. Use Restart under Service to move every lane "
            "now.",
        )
    if name == "version":
        return replace(action, effect="Shows the bot and cgctl versions. Changes nothing.")
    return action


ACTIONS: dict[str, ControlAction] = {
    name: _cryptogames(name, action) for name, action in WOLFBET_ACTIONS.items()
}
