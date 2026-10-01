"""Central place for user-facing message templates.

Design language: bold headers with dividers, generous spacing, consistent
emoji, and a premium feel across every screen of the bot.
"""
from aiogram.types import User as TgUser

from app.core.config import settings

DIV = "━━━━━━━━━━━━━━━━━━"

ERROR_GENERIC = (
    "⚠️ <b>Something went wrong.</b>\n\n"
    "Please try again in a moment.\n\n"
    "If the problem continues, contact support via 🆘 <b>Support</b>."
)
MAINTENANCE = (
    f"🛠 <b>MAINTENANCE</b>\n{DIV}\n\n"
    "The bot is currently undergoing scheduled maintenance "
    "and will be back online shortly.\n\n"
    "Thank you for your patience. 💙"
)
BLOCKED = (
    "🚫 <b>Access Restricted</b>\n\n"
    "Your access to this bot has been limited.\n"
    "If you believe this is a mistake, contact support."
)


def welcome_unverified(bot_name: str, channels: list[dict] | None = None) -> str:
    forced = [c for c in (channels or []) if c.get("force", True)]
    ch_names = "\n".join(
        f"  🔐 {c.get('name') or 'Private Channel'}" for c in forced
    )
    channel_block = f"\n<b>Required channels:</b>\n{ch_names}\n" if ch_names else "\n"
    return (
        f"👋 <b>Welcome to {bot_name}!</b>\n"
        f"{DIV}\n\n"
        "To unlock everything, please join our required channel(s) "
        "and verify your membership.\n"
        f"{channel_block}\n"
        f"{DIV}\n"
        "1️⃣ Join using the buttons below\n"
        "2️⃣ Tap <b>✅ I've Joined — Verify</b>\n\n"
        "🔓 <i>Verification unlocks all features instantly.</i>"
    )


def channel_check_failed() -> str:
    return (
        "⚠️ <b>Verification Unavailable</b>\n\n"
        "We could not check your membership right now.\n\n"
        "Please make sure you have joined the private channel using the button below, "
        "then try again in a moment."
    )


def not_member() -> str:
    return (
        "❌ <b>Not Verified Yet</b>\n\n"
        "You have not joined the private channel.\n\n"
        "1️⃣ Tap <b>Join Private Channel</b>\n"
        "2️⃣ Press <b>I've Joined — Verify</b>"
    )


def verification_success(bot_name: str) -> str:
    return (
        f"✅ <b>VERIFICATION COMPLETE</b>\n{DIV}\n\n"
        f"Welcome to the community — enjoy {bot_name}! 🎉\n\n"
        "You now have full access:\n"
        "📚 Browse all content\n"
        "⭐ Earn points through referrals\n"
        "🆘 Reach support anytime"
    )


def main_menu_text(bot_name: str, tg_user: TgUser) -> str:
    return (
        f"🏠 <b>{bot_name.upper()}</b>\n{DIV}\n\n"
        f"Hey <b>{tg_user.first_name or 'there'}</b>! 👋\n\n"
        "Here's what you can do:\n\n"
        "📖 <b>How to Use</b> — quick start guide\n"
        "👤 <b>My Profile</b> — account &amp; stats\n"
        "🆘 <b>Support</b> — we're here to help\n"
        "🎁 <b>Refers</b> — invite &amp; earn points\n"
        "📚 <b>Content</b> — explore everything"
    )


def how_to_use_text() -> str:
    return (
        "📖 <b>HOW TO USE</b>\n"
        f"{DIV}\n\n"
        "Watch the guide below to understand how everything works.\n\n"
        "<i>After watching, use the menu to explore all available features.</i>"
    )


def content_menu_title() -> str:
    return (
        "📚 <b>CONTENT MENU</b>\n"
        f"{DIV}\n\n"
        "Choose a section below.\n"
        "🔒 <i>marks content that requires points.</i>"
    )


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
        "👤 <b>MY PROFILE</b>\n"
        f"{DIV}\n\n"
        f"📛 Name: <b>{name}</b>\n"
        f"🔗 Username: {username or '—'}\n"
        f"🆔 Telegram ID: <code>{telegram_id}</code>\n"
        f"{DIV}\n"
        f"⭐ Points: <b>{points}</b>\n"
        f"🎁 Successful Referrals: <b>{referral_count}</b>\n"
        f"✅ Verification: {'Completed' if verified else 'Not completed'}\n"
        f"📅 Registered: {registered_at}\n"
        f"{DIV}\n"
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
        "🎁 <b>REFERRAL SYSTEM</b>\n"
        f"{DIV}\n\n"
        f"⭐ <b>{reward} successful referral = {reward} point{'s' if reward != 1 else ''}</b>\n\n"
        "<b>How it works:</b>\n"
        "1️⃣ Copy your referral link\n"
        "2️⃣ Share it with friends\n"
        "3️⃣ They start the bot\n"
        "4️⃣ They complete verification\n"
        "5️⃣ You get the points 🎉\n"
        f"{DIV}\n"
        f"👥 Your referrals: <b>{referral_count}</b>\n"
        f"⭐ Your points: <b>{points}</b>\n"
        f"{DIV}\n"
        "🔗 <b>Your Referral Link:</b>\n"
        f"{referral_link}"
    )


def support_intro() -> str:
    return (
        "🆘 <b>SUPPORT</b>\n"
        f"{DIV}\n\n"
        "Please type your message below.\n\n"
        "Describe your issue or question clearly and our support team will review it.\n\n"
        "📎 <i>You can send text, photos, videos or documents.</i>\n\n"
        "❌ Send /cancel to exit support mode."
    )


def support_received(ticket_id: int) -> str:
    return (
        "✅ <b>REQUEST RECEIVED</b>\n"
        f"{DIV}\n\n"
        f"🎫 Your ticket number is <b>#{ticket_id}</b>.\n\n"
        "Our support team will review your message and get back to you soon. 💬"
    )


def support_too_many_open(limit: int) -> str:
    return (
        "⚠️ <b>Ticket Limit Reached</b>\n\n"
        f"You already have <b>{limit}</b> open tickets.\n\n"
        "Please wait until an existing ticket is resolved before opening a new one."
    )


def support_cooldown(seconds: int) -> str:
    return (
        "⏳ <b>Slow down a little</b>\n\n"
        f"Please wait <b>{seconds} seconds</b> before sending another support request."
    )


def admin_ticket_notification(
    ticket_id: int, name: str, username: str | None, telegram_id: int, message: str, created: str
) -> str:
    return (
        "🆘 <b>NEW SUPPORT TICKET</b>\n"
        f"{DIV}\n\n"
        f"🎫 Ticket: <b>#{ticket_id}</b>\n\n"
        "<b>User:</b>\n"
        f"👤 {name}\n"
        f"🔗 {username or '—'}\n"
        f"🆔 <code>{telegram_id}</code>\n\n"
        "<b>Message:</b>\n"
        f"{message}\n"
        f"{DIV}\n"
        f"🕐 {created}"
    )


def locked_content(required: int, current: int, remaining: int) -> str:
    return (
        "🔒 <b>CONTENT LOCKED</b>\n"
        f"{DIV}\n\n"
        f"This content requires:\n⭐ <b>{required}</b> point{'s' if required != 1 else ''}\n\n"
        f"Your balance: ⭐ <b>{current}</b>\n"
        f"You need: ⭐ <b>{remaining}</b> more\n"
        f"{DIV}\n"
        "💡 <i>Invite friends with your referral link to earn points instantly.</i>"
    )


def broadcast_to_user_note() -> str:
    return "📢 <b>ANNOUNCEMENT</b>\n\n"


def referral_link(bot_username: str, telegram_id: int) -> str:
    return f"https://t.me/{bot_username}?start=ref_{telegram_id}"
