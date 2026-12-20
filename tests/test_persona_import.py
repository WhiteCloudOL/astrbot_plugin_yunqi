"""Generation stays scoped to a role and imports only new selected entries."""

import asyncio
import json
from contextlib import closing
from types import SimpleNamespace

import pytest

from yunqi.adapters.providers import Providers
from yunqi.domain.core import Problem, Target, clock
from yunqi.domain.outputs import PersonaBook
from yunqi.domain.policy import settings
from yunqi.host.identity import HostIdentity, Persona
from yunqi.services import bindings, book
from yunqi.services.prompts import Prompts
from yunqi.storage.database import Database, migrate, rows
from yunqi.web.persona_import import Generate, ImportBooks, generate, save_books

TARGET = Target("source", "local", "instance", "bot", "stable", "云")


def test_persona_generation_uses_verified_prompt_without_mutating_settings(tmp_path):
    """The real provider pipeline receives only the selected persona, even without a session."""

    async def verify():
        db = Database(tmp_path)
        await db.open()
        try:
            w = await db.write(
                lambda c: bindings.create(c, TARGET, "", "Asia/Shanghai", clock())
            )
            prompt = (
                "云在海边小镇生活。" * 500
                + "云常穿亚麻衬衫。蓝湾工坊每周三开窑。云每天07:30起床。每周三09:00至11:00在蓝湾工坊做陶艺。"
            )
            observed = []

            async def llm_generate(**kwargs):
                observed.append(kwargs)
                if "character_names" in json.loads(kwargs["prompt"]):
                    return SimpleNamespace(
                        completion_text=json.dumps(
                            {
                                "items": [
                                    {
                                        "category": "location",
                                        "subject": "蓝湾工坊",
                                        "evidence": "蓝湾工坊每周三开窑。",
                                        "title": "蓝湾工坊",
                                        "body": "每周三开窑。",
                                        "keywords": ["蓝湾工坊"],
                                    },
                                    {
                                        "category": "person",
                                        "subject": "云",
                                        "evidence": "云常穿亚麻衬衫。",
                                        "title": "角色云",
                                        "body": "常穿亚麻衬衫。",
                                        "keywords": ["云"],
                                    },
                                    {
                                        "category": "concept",
                                        "subject": "亚麻衬衫",
                                        "evidence": "云常穿亚麻衬衫。",
                                        "title": "亚麻衬衫",
                                        "body": "角色常穿的衬衫。",
                                        "keywords": ["亚麻"],
                                    },
                                    {
                                        "category": "location",
                                        "subject": "沙漠王国",
                                        "evidence": "沙漠王国有一扇门。",
                                        "title": "沙漠王国",
                                        "body": "有一扇门。",
                                        "keywords": ["沙漠王国"],
                                    },
                                ]
                            }
                        )
                    )
                return SimpleNamespace(
                    completion_text=json.dumps(
                        {
                            "wardrobe": "亚麻衬衫",
                            "wake": {"value": "07:30", "evidence": "云每天07:30起床。"},
                            "sleep": {"value": "22:00", "evidence": "云每天07:30起床。"},
                            "anchors": [
                                {
                                    "title": "做陶艺",
                                    "start": "09:00",
                                    "end": "11:00",
                                    "days": [3],
                                    "location": "蓝湾工坊",
                                    "evidence": "每周三09:00至11:00在蓝湾工坊做陶艺。",
                                },
                                {
                                    "title": "臆造学习",
                                    "start": "09:00",
                                    "end": "11:00",
                                    "days": [1, 2, 3, 4, 5, 6, 7],
                                    "location": "",
                                    "evidence": "每周三09:00至11:00在蓝湾工坊做陶艺。",
                                },
                            ],
                        }
                    )
                )

            async def refresh(force=False):
                return True

            async def session(world, epoch):
                return ""

            context = SimpleNamespace(
                get_all_providers=lambda: [
                    SimpleNamespace(
                        meta=lambda: SimpleNamespace(id="background", model="text")
                    )
                ],
                llm_generate=llm_generate,
            )
            identity = HostIdentity(context)
            identity.refresh = refresh
            identity.inventoried = True
            identity.source = TARGET.host_key
            identity.personas = {
                TARGET.persona_name: Persona(
                    TARGET.persona_key, TARGET.persona_name, prompt, True
                )
            }
            runtime = SimpleNamespace(
                db=db,
                identity=identity,
                providers=Providers(
                    context,
                    db,
                    Prompts(),
                    lambda: False,
                    defaults=lambda: {"background": "background"},
                ),
                session=session,
            )
            result = await generate(
                runtime, w, 1, Generate(kind="profile", preference="侧重衣着")
            )
            assert result["profile"] == {
                "wardrobe": "亚麻衬衫",
                "wake": "07:30",
                "anchors": [
                    {
                        "title": "做陶艺",
                        "start": "09:00",
                        "end": "11:00",
                        "days": [3],
                        "location": "蓝湾工坊",
                    }
                ],
            }
            assert observed[0]["chat_provider_id"] == "background"
            assert json.loads(observed[0]["prompt"]) == {
                "persona": prompt,
                "character_name": TARGET.persona_name,
                "preference": "侧重衣着",
            }
            assert (await db.read(lambda c: settings(c, w)[1])).wardrobe == ""
            books = await generate(runtime, w, 1, Generate(kind="books"))
            assert [item["title"] for item in books["items"]] == ["蓝湾工坊"]
            assert books["filtered"] == 3
            assert (
                json.loads(observed[1]["prompt"])["preference"]
                == (await db.read(lambda c: settings(c, w)[1])).book_preference
            )
            identity.personas[TARGET.persona_name] = Persona(
                TARGET.persona_key, TARGET.persona_name, "字" * 24001, True
            )
            with pytest.raises(Problem, match="24000"):
                await generate(runtime, w, 1, Generate(kind="profile"))
            assert len(observed) == 2
        finally:
            await db.close()

    asyncio.run(verify())


def test_book_import_preserves_existing_and_does_not_duplicate(tmp_path):
    """Normalization, same-body duplicates, and repeated confirmation never overwrite old entries."""
    with closing(migrate(tmp_path / "yunqi.sqlite")) as c:
        w = bindings.create(c, TARGET, "", "Asia/Shanghai", clock())
        ident = book.save(
            c, w, book.Book(title="Blue Bay", body="Blue clay", always=True, enabled=False)
        )
        p = ImportBooks(
            confirm=True,
            items=[
                PersonaBook(title="Ｂｌｕｅ Ｂａｙ", body="Other clay", always=True),
                PersonaBook(title="Another place", body="Blue clay", always=True),
                PersonaBook(title="Kiln", body="Opens Wednesday", keywords=["kiln"]),
                PersonaBook(title="Kiln", body="Duplicate", always=True),
            ],
        )
        assert save_books(c, w, 1, p) == {"imported": 1, "skipped": 3}
        assert save_books(c, w, 1, p) == {"imported": 0, "skipped": 4}
        entries = rows(
            c,
            "SELECT id,title,body,enabled FROM book WHERE world_id=? ORDER BY title",
            (w,),
        )
        assert entries[0] == {
            "id": ident,
            "title": "Blue Bay",
            "body": "Blue clay",
            "enabled": 0,
        }
        assert entries[1]["title"] == "Kiln" and entries[1]["enabled"] == 1


def test_world_book_batch_delete_is_revision_checked(tmp_path):
    """A stale row cannot silently erase the other selected world-book entries."""
    from yunqi.web.forms import BookRemove
    from yunqi.web.operations import execute

    async def run():
        db = Database(tmp_path)
        await db.open()
        try:

            def seed(c):
                w = bindings.create(c, TARGET, "", "Asia/Shanghai", clock())
                items = [
                    book.save(c, w, book.Book(title=title, body="内容", always=True))
                    for title in ("甲", "乙", "丙")
                ]
                return w, items

            w, items = await db.write(seed)
            stale = BookRemove(
                confirm=True,
                items=[{"id": items[0], "revision": 1}, {"id": items[1], "revision": 2}],
            )
            with pytest.raises(Problem):
                await db.write(
                    lambda c: execute(c, "book_remove", w, 1, stale, clock(), prompts=None)
                )
            assert (
                await db.read(
                    lambda c: len(rows(c, "SELECT id FROM book WHERE world_id=?", (w,)))
                )
                == 3
            )
            correct = BookRemove(
                confirm=True,
                items=[{"id": items[0], "revision": 1}, {"id": items[1], "revision": 1}],
            )
            assert (
                await db.write(
                    lambda c: execute(
                        c, "book_remove", w, 1, correct, clock(), prompts=None
                    )
                )
            )["removed"] == 2
            assert (
                await db.read(
                    lambda c: len(rows(c, "SELECT id FROM book WHERE world_id=?", (w,)))
                )
                == 1
            )
        finally:
            await db.close()

    asyncio.run(run())
