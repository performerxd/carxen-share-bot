"""Inline keyboards. Menu/content keyboards are generated dynamically from the database."""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core.config import settings
from app.database.models import MenuItem, User

from app.bot.keyboards.reply import BTN_MAIN_MENU

CB_VERIFY = "verify"
CB_MAIN_MENU = "main_menu"
CB_CONTENT_MENU = "content_menu"
CB_HOWTO = "howto"
CB_PROFILE = "profile"
CB_REFERS = "refers"
CB_SUPPORT_START = "support_start"
CB_SUPPORT_CANCEL = "support_cancel"
CB_MENU_ITEM = "menu:"
CB_BACK_CONTENT = "back_content"


def channel_join_keyboard(channels: list[dict] | None = None) -> InlineKeyboardMarkup:
    """Join buttons for every channel that has an invite link, then Verify."""
    rows: list[list[InlineKeyboardButton]] = []
    for ch in channels or []:
        if ch.get("link"):
            label = f"🔐 Join {ch.get('name') or 'Channel'}"
            if not ch.get("force", True):
                label = f"🌐 {ch.get('name') or 'Channel'} (optional)"
            rows.append([InlineKeyboardButton(text=label, url=ch["link"])])
    if not rows and settings.private_channel_invite_link:
        rows.append(
            [InlineKeyboardButton(text="🔐 Join Private Channel", url=settings.private_channel_invite_link)]
        )
    rows.append([InlineKeyboardButton(text="✅ I've Joined — Verify", callback_data=CB_VERIFY)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_menu_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📖 How to Use", callback_data=CB_HOWTO),
                InlineKeyboardButton(text="👤 My Profile", callback_data=CB_PROFILE),
            ],
            [
                InlineKeyboardButton(text="🆘 Support", callback_data=CB_SUPPORT_START),
                InlineKeyboardButton(text="🎁 Refers", callback_data=CB_REFERS),
            ],
            [InlineKeyboardButton(text="📚 Content", callback_data=CB_CONTENT_MENU)],
        ]
    )


def content_menu_keyboard(items: list[MenuItem], user: User) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for item in items:
        locked = user.points < item.required_points or (
            item.content is not None and user.points < item.content.required_points
        )
        label = f"{item.emoji or '•'} {item.title}"
        if locked and "🔒" not in label:
            label = f"🔒 {label}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"{CB_MENU_ITEM}{item.id}")])
    rows.append([InlineKeyboardButton(text="⬅️ Main Menu", callback_data=CB_MAIN_MENU)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def locked_content_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎁 My Referral Link", callback_data=CB_REFERS)],
            [InlineKeyboardButton(text="👤 My Profile", callback_data=CB_PROFILE)],
            [InlineKeyboardButton(text="⬅️ Back", callback_data=CB_CONTENT_MENU)],
        ]
    )


def after_content_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📚 Content Menu", callback_data=CB_BACK_CONTENT),
                InlineKeyboardButton(text=BTN_MAIN_MENU, callback_data=CB_MAIN_MENU),
            ]
        ]
    )


def profile_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Refer Friends", callback_data=CB_REFERS)],
            [InlineKeyboardButton(text="⬅️ Back", callback_data=CB_MAIN_MENU)],
        ]
    )


def referral_keyboard(referral_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📤 Share Link",
                    url=f"https://t.me/share/url?url={referral_link}&text=Join me!",
                )
            ],
            [InlineKeyboardButton(text="⬅️ Back", callback_data=CB_MAIN_MENU)],
        ]
    )


def support_cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Cancel", callback_data=CB_SUPPORT_CANCEL)]]
    )


def back_to_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Main Menu", callback_data=CB_MAIN_MENU)]]
    )
