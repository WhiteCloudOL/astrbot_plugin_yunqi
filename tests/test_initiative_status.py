"""Keep the empty outreach overview grounded in real scopes and decisions."""

from contextlib import closing

from active_roles import create_active

from yunqi.domain.core import Incoming, Target, uid
from yunqi.services import life, people
from yunqi.storage.database import migrate
from yunqi.web import forms, operations


def test_initiative_overview_counts_only_effective_permissions_and_real_cycle(tmp_path):
    """Primary defaults count, explicit refusals win, and no event body leaves the view."""
    now = 1797576000
    target = Target("test", "local", "bot", "login", "stable", "Cloud")
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        world = create_active(c, target, "", "Asia/Shanghai", now - 3600)
        c.execute("UPDATE world_settings SET delivery=1 WHERE world_id=?", (world,))

        def receive(user, group=""):
            kind = "GroupMessage" if group else "FriendMessage"
            return people.ingest(
                c,
                Incoming(
                    target,
                    f"bot:{kind}:{group or user}",
                    user,
                    "",
                    group,
                    "",
                    uid(),
                    now - 600,
                ),
            )

        owner = receive("owner")
        c.execute("INSERT INTO primary_identity VALUES(?,?,'add')", (world, owner.person))
        friend = receive("friend")
        people.consent(c, world, friend.contact, "daily", True, now - 500)
        disabled = receive("disabled")
        people.edit(
            c,
            world,
            people.Edit(
                contact=disabled.contact,
                revision=1,
                permissions={"private": {"effect": "deny"}},
            ),
            now,
        )
        group = receive("member", "room")
        people.edit(
            c,
            world,
            people.Edit.model_validate(
                {
                    "contact": group.contact,
                    "revision": 1,
                    "permissions": {"group_open": {"effect": "allow"}},
                }
            ),
            now,
        )
        c.execute("INSERT INTO cycle VALUES(?,'initiative',?,0)", (world, now + 600))
        event = life.event(
            c,
            world,
            life.Event(
                title="Confidential title",
                facts="Confidential body",
                start=now - 300,
                end=now - 100,
                status="finished",
            ),
            now,
        )
        c.execute(
            """INSERT INTO share_intent(world_id,event_id,event_version,created_at,expires_at,next_at,decision,reason)
            VALUES(?,?,1,?,?,NULL,'drop','weak_match')""",
            (world, event, now - 100, now + 600),
        )
        assert "initiative_status" in forms.READ

        def read():
            return operations.execute(
                c, "initiative_status", world, 1, forms.Form(), now, prompts=None
            )

        result = read()
        assert (result["private"], result["primary"], result["groups"]) == (2, 1, 1)
        assert result["next_at"] == now + 600 and result["status"] == "no_candidate"
        assert result["pending"] == 0 and result["recent"][0]["reason"] == "weak_match"
        assert "Confidential" not in str(result)
        people.consent(c, world, owner.contact, "all", False, now - 100)
        assert read()["private"] == 1
        c.execute(
            "UPDATE world_settings SET pause_until=? WHERE world_id=?", (now + 900, world)
        )
        assert read()["status"] == "paused"
