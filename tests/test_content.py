"""Content access & delivery tests."""
from app.database.models import Content, ContentType, User
from app.database.repositories.content import ContentRepository, MenuRepository
from app.database.repositories.users import UserRepository
from app.services.content_service import (
    AccessResult,
    check_content_access,
    get_content_for_menu_item,
)


def make_user(points: int) -> User:
    return User(telegram_id=1, points=points, is_verified=True)


def make_content(**kwargs) -> Content:
    defaults = dict(
        title="Test", content_type=ContentType.TEXT, text_content="hello",
        required_points=0, is_active=True, sort_order=0,
    )
    defaults.update(kwargs)
    return Content(**defaults)


def test_free_content_accessible():
    access = check_content_access(make_content(required_points=0), make_user(0))
    assert access.result == AccessResult.OK


def test_locked_content_denied():
    access = check_content_access(make_content(required_points=10), make_user(7))
    assert access.result == AccessResult.LOCKED
    assert access.required_points == 10


def test_user_with_enough_points_can_access():
    access = check_content_access(make_content(required_points=10), make_user(10))
    assert access.result == AccessResult.OK
    access = check_content_access(make_content(required_points=25), make_user(100))
    assert access.result == AccessResult.OK


def test_disabled_content_unavailable():
    access = check_content_access(make_content(is_active=False), make_user(1000))
    assert access.result == AccessResult.INACTIVE


async def test_menu_item_uses_max_of_item_and_content_points(session):
    users = UserRepository(session)
    user = await users.create(telegram_id=8001, username=None, first_name="X", last_name=None, language_code=None)
    user.points = 7

    from app.database.repositories.content import ContentRepository, MenuRepository

    content = await ContentRepository(session).create(
        title="Premium", content_type=ContentType.TEXT, text_content="secret",
        required_points=10, is_active=True, sort_order=0,
    )
    menu = await MenuRepository(session).create(
        title="Premium button", content_id=content.id, required_points=0,
        is_active=True, sort_order=0,
    )

    access, _, required = await get_content_for_menu_item(session, menu.id, user)
    assert access.result == AccessResult.LOCKED
    assert required == 10

    user.points = 10
    access, _, required = await get_content_for_menu_item(session, menu.id, user)
    assert access.result == AccessResult.OK


async def test_menu_item_level_lock(session):
    users = UserRepository(session)
    user = await users.create(telegram_id=8002, username=None, first_name="Y", last_name=None, language_code=None)
    user.points = 5

    content = await ContentRepository(session).create(
        title="Free text", content_type=ContentType.TEXT, text_content="hi",
        required_points=0, is_active=True, sort_order=0,
    )
    menu = await MenuRepository(session).create(
        title="VIP gate", content_id=content.id, required_points=25,
        is_active=True, sort_order=0,
    )
    access, _, required = await get_content_for_menu_item(session, menu.id, user)
    assert access.result == AccessResult.LOCKED
    assert required == 25


async def test_inactive_content_via_menu_is_unavailable(session):
    users = UserRepository(session)
    user = await users.create(telegram_id=8003, username=None, first_name="Z", last_name=None, language_code=None)
    user.points = 999

    content = await ContentRepository(session).create(
        title="Disabled", content_type=ContentType.TEXT, text_content="hi",
        required_points=0, is_active=False, sort_order=0,
    )
    menu = await MenuRepository(session).create(
        title="Disabled button", content_id=content.id, required_points=0,
        is_active=True, sort_order=0,
    )
    access, _, _ = await get_content_for_menu_item(session, menu.id, user)
    assert access.result == AccessResult.INACTIVE
