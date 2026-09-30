"""Central place for user-facing message templates."""
from aiogram.types import User as TgUser

from app.core.config import settings

ERROR_GENERIC = (
    "⚠️ Something went wrong.\n\nPlease try again.\n\n"
    "If the problem continues, contact support."
)
MAINTENANCE = (
    "🛠 <b>Maintenance</b>\n\n"
    "The bot is currently undergoing maintenance and will be back shortly.\n\n"
    "Thank you for your patience."
)
BLOCKED = "🚫 Your access to this bot has been restricted. Contact support if you believe this is a mistake."


def welcome_unverified(bot_name: str) -> str:
    return (
        f"👋 <b>Welcome to {bot_name}!</b>\n\n"
        "To continue, please join our private channel and verify your membership.\n\n"
        "After verification, all available features will be unlocked."
    )


def channel_check_failed() -> str:
    return (
        "⚠️ We could not verify your membership right now.\n\n"
        "Please make sure you have joined the private channel using the button below, "
        "then try again in a moment."
    )


def not_member() -> str:
    return (
        "❌ You have not joined the private channel yet.\n\n"
        "Please join using the button below, then press <b>Verify</b> again."
    )


def verification_success(bot_name: str) -> str:
    return (
        "✅ <b>Verification completed successfully!</b>\n\n"
        f"Welcome to the community, and enjoy {bot_name}.\n"
        "You can now access all available content and start earning points through referrals."
    )


def main_menu_text(bot_name: str, tg_user: TgUser) -> str:
    return (
        f"🏠 <b>Main Menu</b> — {bot_name}\n\n"
        f"Hello, {tg_user.first_name or 'there'}! 👋\n\n"
        "Choose an option below:\n"
        "📖 <b>How to Use</b> — learn how the bot works\n"
        "👤 <b>My Profile</b> — your account and points\n"
        "🆘 <b>Support</b> — contact our team\n"
        "🎁 <b>Refers</b> — invite friends and earn points\n"
        "📚 <b>Content</b> — browse available content"
    )


def how_to_use_text() -> str:
    return "📖 HOW TO USE\n\nWatch the guide below to understand how the bot works.\n\nAfter watching, use the menu to explore the available features."


def content_menu_title() -> str:
    return "📚 <b>CONTENT MENU</b>\n\nChoose a section below. 🔒 marks content that requires points."


def profile_text(
    name: str,
    username: str | None,
    telegram_id: int,
    referral_count: int,
    points: int,
    referral_link: str,
    verified: bool,
    registered_at: str,
) -> str:
    return (
        "👤 <b>MY PROFILE</b>\n\n"
        f"Name: <b>{name}</b>\n"
        f"Username: {username or '—'}\n"
        f"Telegram ID: <code>{telegram_id}</code>\n\n"
        f"🎁 Successful Referrals: <b>{referral_count}</b>\n"
        f"⭐ Total Points: <b>{points}</b>\n\n"
        f"✅ Verification: {'Completed' if verified else 'Not completed'}\n"
        f"📅 Registered: {registered_at}\n\n"
        "🔗 <b>Your Referral Link:</b>\n"
        f"{referral_link}"
    )


def referral_text(
    points: int,
    referral_count: int,
    reward: int,
    referral_link: str,
) -> str:
    return (
        "🎁 <b>REFERRAL SYSTEM</b>\n\n"
        "Invite your friends using your personal referral link.\n\n"
        f"⭐ {reward} successful referral{'s' if reward != 1 else ''} = "
        f"{reward} point{'s' if reward != 1 else ''}\n\n"
        "<b>How it works:</b>\n"
        "1. Copy your referral link.\n"
        "2. Send it to your friends.\n"
        "3. Your friend starts the bot.\n"
        "4. Your friend completes the required verification.\n"
        "5. You receive the points.\n\n"
        f"Your referrals: <b>{referral_count}</b>\n"
        f"Your points: <b>{points}</b>\n\n"
        "🔗 <b>Your Referral Link:</b>\n"
        f"{referral_link}"
    )


def support_intro() -> str:
    return (
        "🆘 <b>SUPPORT</b>\n\n"
        "Please type your message below.\n\n"
        "Describe your issue or question clearly and our support team will review it.\n\n"
        "You can send text, photos, videos or documents."
    )


def support_received(ticket_id: int) -> str:
    return (
        "✅ <b>Support request received.</b>\n\n"
        f"Your ticket number is <b>#{ticket_id}</b>.\n\n"
        "Our support team will review your message."
    )


def support_too_many_open(limit: int) -> str:
    return (
        "⚠️ You already have "
        f"<b>{limit}</b> open tickets.\n\n"
        "Please wait until an existing ticket is resolved before opening a new one."
    )


def support_cooldown(seconds: int) -> str:
    return (
        "⏳ You just sent a support request.\n\n"
        f"Please wait {seconds} seconds before sending another one."
    )


def admin_ticket_notification(
    ticket_id: int, name: str, username: str | None, telegram_id: int, message: str, created: str
) -> str:
    return (
        "🆘 <b>NEW SUPPORT TICKET</b>\n\n"
        f"Ticket: <b>#{ticket_id}</b>\n\n"
        "<b>User:</b>\n"
        f"{name}\n"
        f"{username or ''}\n"
        f"ID: <code>{telegram_id}</code>\n\n"
        "<b>Message:</b>\n"
        f"{message}\n\n"
        f"Created:\n{created}"
    )


def locked_content(required: int, current: int, remaining: int) -> str:
    return (
        "🔒 <b>CONTENT LOCKED</b>\n\n"
        f"This content requires:\n⭐ <b>{required}</b> point{'s' if required != 1 else ''}\n\n"
        "Your current balance:\n"
        f"⭐ <b>{current}</b> point{'s' if current != 1 else ''}\n\n"
        "You need:\n"
        f"⭐ <b>{remaining}</b> more point{'s' if remaining != 1 else ''}\n\n"
        "Invite more people to earn additional points."
    )


def broadcast_to_user_note() -> str:
    return "📢 <b>Announcement</b>\n\n"


def referral_link(bot_username: str, telegram_id: int) -> str:
    return f"https://t.me/{bot_username}?start=ref_{telegram_id}"
