"""Reply keyboards (persistent navigation)."""
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

BTN_CONTENT = "🗂 Content"
BTN_PROFILE = "🗄 My Account"
BTN_REFERS = "🎁 Refers 💎"
BTN_SUPPORT = "⚙ Support"
BTN_HOWTO = "📖 How to Use"
BTN_MAIN_MENU = "🏠 Main Menu"

ALL_BUTTONS = {BTN_CONTENT, BTN_PROFILE, BTN_REFERS, BTN_SUPPORT, BTN_HOWTO, BTN_MAIN_MENU}


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_CONTENT, style="primary")],
            [
                KeyboardButton(text=BTN_REFERS, style="success"),
                KeyboardButton(text=BTN_SUPPORT, style="success"),
            ],
            [
                KeyboardButton(text=BTN_HOWTO, style="danger"),
                KeyboardButton(text=BTN_PROFILE, style="primary"),
            ],
            [KeyboardButton(text=BTN_MAIN_MENU)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Choose an option…",
    )
