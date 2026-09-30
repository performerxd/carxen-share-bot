"""FSM states."""
from aiogram.fsm.state import State, StatesGroup


class SupportStates(StatesGroup):
    waiting_message = State()


class AdminBroadcastStates(StatesGroup):
    choosing_audience = State()
    waiting_content = State()
    confirming = State()
