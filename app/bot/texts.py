"""Central place for user-facing message templates.

Design language: bold headers with dividers, generous spacing, consistent
emoji, and a premium feel across every screen of the bot.
"""
from aiogram.types import User as TgUser

from app.core.config import settings

DIV = "━━━━━━━━━━━━━━━━━━"

# Unicode accents used across bot texts.
DIAMOND = "💎"
STAR = "⭐"
SPARK = "✦"
BOLT = "⚡"
GEAR = "⚙"
BASKET = "🗂"
CUP = "🏆"

# ---------------------------------------------------------------------------
# Telegram Premium custom emoji support.
# Admin configures custom-emoji IDs in Settings → Premium emoji JSON.
# ---------------------------------------------------------------------------
_PREMIUM_EMOJI: dict[str, str] = {}


def configure_premium_emoji(mapping: dict[str, str]) -> None:
    """Set the active custom-emoji ID map (name -> emoji id).

    IDs must be numeric; malformed entries are dropped so one bad paste
    cannot poison every outgoing message.
    """
    global _PREMIUM_EMOJI
    clean: dict[str, str] = {}
    for k, v in (mapping or {}).items():
        v = str(v).strip().strip('"').strip("'")
        if v.isdigit():
            clean[str(k)] = v
    _PREMIUM_EMOJI = clean


def pe(name: str, fallback: str) -> str:
    """Render a Premium custom emoji when configured, else the fallback."""
    emoji_id = _PREMIUM_EMOJI.get(name)
    if not emoji_id:
        return fallback
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'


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
    optional = [c for c in (channels or []) if not c.get("force", True)]
    lines: list[str] = []
    for c in forced:
        lines.append(f"  {pe('spark', SPARK)} {c.get('name') or 'Private Channel'}")
    for c in optional:
        lines.append(f"  {pe('spark', SPARK)} {c.get('name') or 'Community'}")
    channel_block = ("\n<b>Join our channels:</b>\n" + "\n".join(lines) + "\n") if lines else "\n"
    return (
        f"<i>Welcome to {bot_name}. This bot gives you premium access, "
        f"locked content and rewards.</i> {pe('diamond', DIAMOND)}\n"
        f"{DIV}\n"
        f"▍<i>[ 🔐 ] Join the channels to unlock the bot</i> {pe('rocket', '✈️')}\n"
        f"{DIV}\n"
        f"{channel_block}\n"
        f"{pe('spark', SPARK)} Join using the buttons below\n"
        f"{pe('spark', SPARK)} Then tap <b>✅ I've Joined — Verify</b>\n\n"
        f"<i>Verification takes one tap and unlocks everything.</i>"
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
        f"{pe('num1', '1️⃣')} Tap <b>Join Private Channel</b>\n"
        f"{pe('num2', '2️⃣')} Press <b>I've Joined — Verify</b>"
    )


def verification_success(bot_name: str) -> str:
    return (
        f"✅ <b>VERIFICATION COMPLETE</b>\n{DIV}\n\n"
        f"<i>Welcome to the community — enjoy {bot_name}!</i> 🎉\n\n"
        f"{SPARK} Browse all content\n"
        f"{SPARK} Earn points through referrals\n"
        f"{SPARK} Reach support anytime"
    )


def rejoin_required(channels: list[dict] | None = None) -> str:
    names = "\n".join(
        f"  {SPARK} {c.get('name') or 'Channel'}" for c in (channels or [])
    )
    listing = f"\n{names}\n" if names else "\n"
    return (
        f"🔐 <b>ACCESS PAUSED</b>\n{DIV}\n\n"
        "<i>You left one of our channels. Rejoin to unlock the bot again.</i>\n"
        f"{listing}\n"
        f"{SPARK} Join using the buttons below\n"
        f"{SPARK} Then tap <b>✅ I've Joined — Verify</b>"
    )


CONTENT_TTL_SECONDS = 120


def quick_nav() -> str:
    return f"{pe('point_down', '👇')} <i>Quick navigation:</i>"


def self_destruct_note(seconds: int = CONTENT_TTL_SECONDS) -> str:
    return (
        f"\n\n⏳ <i>This file will be deleted in {seconds // 60} minutes.\n"
        "📤 Forward it to someone (or Saved Messages) to keep it.</i>"
    )


def main_menu_text(bot_name: str, tg_user: TgUser) -> str:
    return (
        f"<i>Welcome to {bot_name}.</i> {pe('diamond', DIAMOND)}\n"
        f"{DIV}\n"
        f"▍<i>[ {pe('point_up', '👆')} ] The most important buttons</i> {pe('rocket', '✈️')}\n"
        f"{DIV}\n"
        f"- <b>Content</b> {pe('basket', BASKET)}\n"
        f"- <b>My Account</b> {pe('card', '🗄')}\n"
        f"- <b>Refers</b> {pe('diamond', DIAMOND)}\n"
        f"- <b>Support</b> {pe('gear', GEAR)}\n"
        f"- <b>How to Use</b> {pe('book', '📖')}"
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
        f"{pe('user', '👤')} <b>MY PROFILE</b>\n"
        f"{DIV}\n\n"
        f"{pe('name', '📛')} Name: <b>{name}</b>\n"
        f"{pe('link', '🔗')} Username: {username or '—'}\n"
        f"{pe('id', '🆔')} Telegram ID: <code>{telegram_id}</code>\n"
        f"{DIV}\n"
        f"{pe('star', '⭐')} Points: <b>{points}</b>\n"
        f"{pe('gift', '🎁')} Successful Referrals: <b>{referral_count}</b>\n"
        f"{pe('check', '✅')} Verification: {'Completed' if verified else 'Not completed'}\n"
        f"{pe('calendar', '📅')} Registered: {registered_at}\n"
        f"{DIV}\n"
        f"{pe('link', '🔗')} <b>Your Referral Link:</b>\n"
        f"{referral_link}"
    )


def referral_text(
    points: int,
    referral_count: int,
    reward: int,
    referral_link: str,
) -> str:
    return (
        f"{pe('gift', '🎁')} <b>REFERRAL SYSTEM</b>\n"
        f"{DIV}\n\n"
        f"{pe('star', '⭐')} <b>{reward} successful referral = {reward} point{'s' if reward != 1 else ''}</b>\n\n"
        "<b>How it works:</b>\n"
        f"{pe('num1', '1️⃣')} Copy your referral link\n"
        f"{pe('num2', '2️⃣')} Share it with friends\n"
        f"{pe('num3', '3️⃣')} They start the bot\n"
        f"{pe('num4', '4️⃣')} They complete verification\n"
        f"{pe('num5', '5️⃣')} You get the points {pe('party', '🎉')}\n"
        f"{DIV}\n"
        f"{pe('people', '👥')} Your referrals: <b>{referral_count}</b>\n"
        f"{pe('star', '⭐')} Your points: <b>{points}</b>\n"
        f"{DIV}\n"
        f"{pe('link', '🔗')} <b>Your Referral Link:</b>\n"
        f"{referral_link}"
    )


def support_intro() -> str:
    return (
        f"{pe('support', '🆘')} <b>SUPPORT</b>\n"
        f"{DIV}\n\n"
        "Please type your message below.\n\n"
        "Describe your issue or question clearly and our support team will review it.\n\n"
        f"{pe('attach', '📎')} <i>You can send text, photos, videos or documents.</i>\n\n"
        f"{pe('cancel', '❌')} Send /cancel to exit support mode."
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


def points_updated(amount: int, new_balance: int, reason: str) -> str:
    sign = "+" if amount > 0 else ""
    return (
        f"{pe('star', '⭐')} <b>POINTS UPDATED</b>\n"
        f"{DIV}\n\n"
        "An administrator updated your balance.\n\n"
        f"Change: <b>{sign}{amount}</b>\n"
        f"{pe('star', '⭐')} New balance: <b>{new_balance}</b>\n\n"
        f"{pe('gear', '⚙')} Reason: {reason}"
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
    return f"https://t.me/{bot_username.lstrip('@')}?start=ref_{telegram_id}"
