from meme_maker.identity import poster_from_member, webhook_safe_name

GUILD = 111111111111111111


def member(**overrides):
    user = {"id": "222222222222222222", "username": "frogfan", "global_name": None, "avatar": None}
    user.update(overrides.pop("user", {}))
    return {"user": user, "nick": None, "avatar": None, **overrides}


def test_server_nickname_and_server_avatar_win():
    poster = poster_from_member(member(nick="Murloc King", avatar="abc", user={"global_name": "Frog", "avatar": "def"}), GUILD)
    assert poster.display_name == "Murloc King"
    assert poster.avatar_url == f"https://cdn.discordapp.com/guilds/{GUILD}/users/222222222222222222/avatars/abc.png?size=256"


def test_falls_back_to_global_name_and_user_avatar():
    poster = poster_from_member(member(user={"global_name": "Frog", "avatar": "def"}), GUILD)
    assert poster.display_name == "Frog"
    assert poster.avatar_url == "https://cdn.discordapp.com/avatars/222222222222222222/def.png?size=256"


def test_user_without_avatar_gets_their_default_avatar():
    poster = poster_from_member(member(), GUILD)
    assert poster.display_name == "frogfan"
    assert poster.avatar_url == f"https://cdn.discordapp.com/embed/avatars/{(222222222222222222 >> 22) % 6}.png"


def test_names_discord_rejects_for_webhooks_are_defused():
    assert "discord" not in webhook_safe_name("Discord Mod", "x").lower()
    assert webhook_safe_name("everyone", "frogfan") == "frogfan"
    assert len(webhook_safe_name("a" * 200, "x")) == 80
