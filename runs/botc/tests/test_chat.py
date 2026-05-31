from __future__ import annotations

import json
import time

import pytest
from pymcclient.world import WorldCache

from botc.main import build_parser
from botc.deepseek import build_messages, minecraft_safe_reply, parse_deepseek_reply
from botc.minecraft import (
    AutomationStep,
    AimTarget,
    BotAStarPathfinder,
    BotConfig,
    BotC,
    BotTaskController,
    AuthState,
    ChatCommand,
    ChildBotRunner,
    bot_help_text,
    choose_menu_slot,
    command_candidate_texts,
    deepseek_online_players_context,
    disconnect_client,
    direction_from_rotation,
    entity_by_name,
    execute_bot_action,
    extract_sender,
    fabric_payload_to_command,
    fabric_connect_candidates,
    parse_automation_program,
    parse_chat_command,
    parse_host_port,
    parse_owner_command,
    resolve_aim_target,
    is_truncated_duplicate_command,
    is_pve_attackable_entity,
    split_minecraft_messages,
    update_auth_state,
)
from botc.movement import MovementNavigator


def block_state_id(world: WorldCache, name: str) -> int:
    return min(world.block_registry.states_for_name(name))


def flat_test_world(*, x_range: range = range(-2, 6), z_range: range = range(-3, 4), y: int = 64) -> WorldCache:
    world = WorldCache()
    air = block_state_id(world, "air")
    stone = block_state_id(world, "stone")
    for x in x_range:
        for z in z_range:
            world.set_block(x, y - 1, z, stone)
            world.set_block(x, y, z, air)
            world.set_block(x, y + 1, z, air)
            world.set_block(x, y + 2, z, air)
    return world


def test_parse_public_chat_command_with_angle_sender() -> None:
    command = parse_chat_command("<Steve> !chat hello bot")

    assert command is not None
    assert command.kind == "chat"
    assert command.sender == "Steve"
    assert command.message == "hello bot"


def test_cli_direct_entry_flags() -> None:
    parser = build_parser()

    args = parser.parse_args(["--entry-flow", "direct"])
    assert args.entry_flow == "direct"
    assert not args.direct_entry

    args = parser.parse_args(["--direct-entry"])
    assert args.direct_entry

    args = parser.parse_args(["--op", "Admin", "--operator", "Builder"])
    assert args.operators == ["Admin", "Builder"]

    args = parser.parse_args(["--no-srv"])
    assert args.no_srv


def test_parse_private_tell_command_with_colon_sender() -> None:
    command = parse_chat_command("[VIP] Alex: !tell say this privately")

    assert command is not None
    assert command.kind == "tell"
    assert command.sender == "Alex"
    assert command.message == "say this privately"


def test_parse_commands_from_private_tell_formats() -> None:
    whispered = parse_chat_command("Alex whispers to you: !goto 1 64 2")
    chinese = parse_chat_command("Steve 悄悄地对你说: !respawn")
    arrow = parse_owner_command("awndawd1 -> bot751225: &slot 3")

    assert whispered is not None
    assert whispered.sender == "Alex"
    assert whispered.kind == "goto"
    assert whispered.message == "1 64 2"
    assert chinese is not None
    assert chinese.sender == "Steve"
    assert chinese.kind == "respawn"
    assert arrow is not None
    assert arrow.sender == "awndawd1"
    assert arrow.kind == "slot"


def test_parse_command_without_sender() -> None:
    command = parse_chat_command("!chat no sender")

    assert command is not None
    assert command.kind == "chat"
    assert command.sender is None
    assert command.message == "no sender"


def test_command_candidate_texts_combines_split_sender_and_command() -> None:
    candidates = command_candidate_texts(["Alex", "!tell hello", "ignored"])

    assert "Alex: !tell hello" in candidates


def test_parse_command_after_multiple_server_prefixes() -> None:
    command = parse_chat_command("[World] [VIP] Some_Player >> !chat works for everyone")

    assert command is not None
    assert command.kind == "chat"
    assert command.sender == "Some_Player"
    assert command.message == "works for everyone"


def test_parse_command_without_space_after_angle_sender() -> None:
    command = parse_chat_command("<Steve>!tell no space still works")

    assert command is not None
    assert command.kind == "tell"
    assert command.sender == "Steve"
    assert command.message == "no space still works"


def test_extract_sender_uses_last_name_before_command() -> None:
    assert extract_sender("[公会] [MVP] FirstName -> Real_Name:") == "Real_Name"


def test_parse_admin_history_commands() -> None:
    append = parse_chat_command("<Admin> !appendhistory The player likes anchors")
    clear = parse_chat_command("<Admin> !clearhistory")
    system = parse_chat_command("<Admin> !system Always answer in Chinese")

    assert append is not None
    assert append.kind == "appendhistory"
    assert append.sender == "Admin"
    assert append.message == "The player likes anchors"
    assert clear is not None
    assert clear.kind == "clearhistory"
    assert clear.sender == "Admin"
    assert clear.message == ""
    assert system is not None
    assert system.kind == "system"
    assert system.message == "Always answer in Chinese"


def test_parse_mcclient_action_commands() -> None:
    attack = parse_chat_command("<Admin> !attack 6")
    respawn = parse_chat_command("<Admin> !respawn")
    dig = parse_chat_command("<Admin> !dig start 1 2 3 1")
    help_command = parse_chat_command("<Admin> !help")
    list_command = parse_chat_command("<Admin> !list")

    assert attack is not None
    assert attack.kind == "attack"
    assert attack.message == "6"
    assert respawn is not None
    assert respawn.kind == "respawn"
    assert respawn.message == ""
    assert dig is not None
    assert dig.kind == "dig"
    assert dig.message == "start 1 2 3 1"
    assert help_command is not None
    assert help_command.kind == "help"
    assert help_command.message == ""
    assert list_command is not None
    assert list_command.kind == "list"


def test_parse_multi_bot_commands() -> None:
    create = parse_chat_command("<Admin> !create_bot bota player")
    create_rbot = parse_chat_command("<Admin> !create_rbot botr")
    ctrl = parse_chat_command("<Admin> !ctrl_bot bota start_use")
    owner = parse_owner_command("<player> &start_use")
    switch = parse_owner_command("<player> &switch botr")
    logout = parse_owner_command("<player> &logout")
    auto = parse_owner_command("<player> &auto save eat slot 1; start_use; wait 1; release_use")
    owner_plain = parse_owner_command("awndawd1 &slot 3")
    owner_ranked = parse_owner_command("[World] [VIP] awndawd1 &attack")

    assert create is not None
    assert create.kind == "create_bot"
    assert create.message == "bota player"
    assert create_rbot is not None
    assert create_rbot.kind == "create_rbot"
    assert create_rbot.message == "botr"
    assert ctrl is not None
    assert ctrl.kind == "ctrl_bot"
    assert ctrl.message == "bota start_use"
    assert owner is not None
    assert owner.prefix == "&"
    assert owner.kind == "start_use"
    assert owner.sender == "player"
    assert switch is not None
    assert switch.kind == "switch"
    assert switch.message == "botr"
    assert logout is not None
    assert logout.kind == "logout"
    assert logout.sender == "player"
    assert parse_chat_command("<Admin> !logout") is None
    assert auto is not None
    assert auto.kind == "auto"
    assert auto.message == "save eat slot 1; start_use; wait 1; release_use"
    assert parse_chat_command("<Admin> !auto list") is None
    assert owner_plain is not None
    assert owner_plain.sender == "awndawd1"
    assert owner_plain.kind == "slot"
    assert owner_plain.message == "3"
    assert owner_ranked is not None
    assert owner_ranked.sender == "awndawd1"
    assert owner_ranked.kind == "attack"
    assert parse_chat_command("<Admin> !function foo") is not None
    assert parse_owner_command("<player> &function foo") is None
    assert parse_owner_command("<player> &function_stop") is None
    assert parse_owner_command("<player> &function_force_stop") is None


def test_connect_fabric_command_parses_and_addr_defaults() -> None:
    command = parse_chat_command("<Admin> !connect_fabric 127.0.0.1:8765")

    assert command is not None
    assert command.kind == "connect_fabric"
    assert command.message == "127.0.0.1:8765"
    assert parse_host_port("127.0.0.1:8765", default_port=8765) == ("127.0.0.1", 8765)
    assert parse_host_port("localhost", default_port=8765) == ("localhost", 8765)
    assert fabric_connect_candidates("127.0.0.1") == ["127.0.0.1", "localhost", "::1"]
    assert fabric_connect_candidates("::1") == ["::1", "localhost", "127.0.0.1"]


def test_fabric_payload_to_command_with_aim() -> None:
    command = fabric_payload_to_command(
        {
            "type": "command",
            "sender": "Admin",
            "command": "!goto aim",
            "aim": {"x": 1.2, "y": 64.0, "z": 3.4, "blockX": 1, "blockY": 64, "blockZ": 3, "face": 1, "entityId": -1},
        }
    )

    assert command is not None
    assert command.kind == "goto"
    assert command.sender == "Admin"
    assert command.aim_target == AimTarget(1, 64, 3, 1, (1.2, 64.0, 3.4))


def test_fabric_payload_rejects_malformed_payloads() -> None:
    assert fabric_payload_to_command({"type": "not_command"}) is None
    assert fabric_payload_to_command({"type": "command", "sender": "", "command": "!list"}) is None


def test_op_commands_require_real_sender_prefix() -> None:
    assert parse_chat_command("History(op): !appendhistory <text> | !clearhistory") is None
    assert parse_chat_command("AI: !start_use") is None
    assert parse_chat_command("<Admin> !start_use") is not None
    direct_command = parse_chat_command("!start_use", allow_op_without_sender=True)
    assert direct_command is not None
    assert direct_command.sender is None
    assert direct_command.kind == "start_use"
    assert parse_owner_command("Owner: &start_use") is None
    assert parse_owner_command("ChildBot: &slot <0-8> | &start_use") is None
    assert parse_owner_command("bot981293: Owner: &<operation> args, e.g. &start_use or &slot") is None


def test_execute_simple_bot_actions() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def respawn(self) -> None:
            self.calls.append(("respawn", None))

        def select_hotbar_slot(self, slot: int) -> None:
            self.calls.append(("slot", slot))

        def drop_item(self) -> None:
            self.calls.append(("drop_item", None))

    client = FakeClient()

    assert execute_bot_action(client, parse_chat_command("<Admin> !respawn")).startswith("Respawn")
    assert execute_bot_action(client, parse_chat_command("<Admin> !slot 4")).startswith("Selected")
    assert execute_bot_action(client, parse_chat_command("<Admin> !dropone")).startswith("Dropped")
    assert client.calls == [("respawn", None), ("slot", 4), ("drop_item", None)]


def test_inventory_item_commands() -> None:
    class Item:
        def __init__(self, item_id: int, count: int, item_name: str | None = None) -> None:
            self.item_id = item_id
            self.count = count
            self.item_name = item_name

    class Slot:
        def __init__(self, slot: int, item_id: int, count: int, item_name: str | None = None) -> None:
            self.slot = slot
            self.item = Item(item_id, count, item_name)
            self.is_empty = False

    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def get_inventory_view(self):
            class View:
                def non_empty_items(self):
                    return [Slot(10, 4321, 1, "minecraft:diamond_sword"), Slot(11, 9999, 2)]

            return View()

        def move_inventory_slot_to_hotbar(self, source: int, hotbar: int) -> None:
            self.calls.append(("move_hotbar", (source, hotbar)))

        def move_item_to_hotbar(self, item_id: int, hotbar: int) -> int:
            self.calls.append(("item_hotbar", (item_id, hotbar)))
            return 11

        def equip_armor_slot(self, source: int, armor=None) -> None:
            self.calls.append(("equip", (source, armor)))
            return source

    client = FakeClient()

    assert execute_bot_action(client, parse_chat_command("<Admin> !items")) == "Inventory items (2): 10:minecraft:diamond_sword(4321)x1, 11:id=9999(9999)x2"
    assert execute_bot_action(client, parse_chat_command("<Admin> !move_to_hotbar 10 2")) == "Moved inventory slot 10 to hotbar 2."
    assert execute_bot_action(client, parse_chat_command("<Admin> !item_to_hotbar 9999 3")) == "Moved item_id 9999 from slot 11 to hotbar 3."
    assert (
        execute_bot_action(client, parse_chat_command("<Admin> !equip_armor 10 helmet"))
        == "Equipped armor from slot 10 using server equipment logic hint=helmet."
    )
    assert client.calls == [
        ("move_hotbar", (10, 2)),
        ("item_hotbar", (9999, 3)),
        ("equip", (10, "helmet")),
    ]


def test_truncated_duplicate_command_candidates_are_ignored() -> None:
    full = ChatCommand("wear_armor", "0 helmet", "awndawd", "<awndawd> !wear_armor 0 helmet")
    shorter = ChatCommand("wear_armor", "0 helme", "awndawd", "<awndawd> !wear_armor 0 helme")
    shortest = ChatCommand("wear_armor", "0 hel", "awndawd", "<awndawd> !wear_armor 0 hel")
    different = ChatCommand("wear_armor", "1 hel", "awndawd", "<awndawd> !wear_armor 1 hel")

    commands = [full, shorter, shortest, different]

    assert not is_truncated_duplicate_command(full, commands)
    assert is_truncated_duplicate_command(shorter, commands)
    assert is_truncated_duplicate_command(shortest, commands)
    assert not is_truncated_duplicate_command(different, commands)


def test_truncated_duplicate_filter_handles_different_known_command_prefixes() -> None:
    full = ChatCommand("inventory_items", "", "awndawd", "<awndawd> !inventory_items")
    shorter_known = ChatCommand("inventory", "", "awndawd", "<awndawd> !inventory")
    unrelated = ChatCommand("items", "", "awndawd", "<awndawd> !items")

    assert is_truncated_duplicate_command(shorter_known, [full, shorter_known])
    assert not is_truncated_duplicate_command(unrelated, [full, unrelated])


def test_all_recent_bot_action_commands_parse() -> None:
    command_names = [
        "connect_fabric 127.0.0.1:8765",
        "move_to_hotbar 10 2",
        "item_to_hotbar 9999 3",
        "equip_armor 10 helmet",
        "wear_armor 10 boots",
        "inventory_items",
        "items",
        "players",
        "goto aim",
        "useblock aim",
        "dig start aim",
    ]

    for text in command_names:
        command = parse_chat_command(f"<Admin> !{text}")
        assert command is not None, text
        assert command.kind == text.split()[0]


def test_online_players_command_uses_tracker_list() -> None:
    class Entities:
        def online_players(self) -> list[str]:
            return ["Alex", "Steve"]

    class FakeClient:
        entities = Entities()

    assert execute_bot_action(FakeClient(), parse_chat_command("<Admin> !list")) == "Online players (2): Alex, Steve"
    assert execute_bot_action(FakeClient(), parse_chat_command("<Admin> !players")) == "Online players (2): Alex, Steve"
    assert deepseek_online_players_context(FakeClient()) == "Online players (2): Alex, Steve."


def test_aim_direction_and_raycast_hits_cached_block() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(-1, 2), z_range=range(-1, 5), y=65)
            self.world.set_block(0, 65, 3, block_state_id(self.world, "stone"))

    dx, dy, dz = direction_from_rotation(0.0, 0.0)
    assert abs(dx) < 1e-9
    assert abs(dy) < 1e-9
    assert dz == 1.0

    target = resolve_aim_target(FakeClient(), max_distance=6.0)

    assert (target.x, target.y, target.z) == (0, 65, 3)
    assert target.face == 2


def test_aim_commands_resolve_coordinates() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(-1, 2), z_range=range(-1, 5), y=65)
            self.world.set_block(0, 65, 3, block_state_id(self.world, "stone"))
            self.calls: list[tuple[str, object]] = []

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.calls.append(("look", (round(yaw, 3), round(pitch, 3), on_ground)))

        def use_held_item_on_block(self, x: int, y: int, z: int, *, face: int = 1) -> None:
            self.calls.append(("useblock", (x, y, z, face)))

        def start_digging(self, x: int, y: int, z: int, *, face: int = 1) -> None:
            self.calls.append(("dig", (x, y, z, face)))

    client = FakeClient()

    assert execute_bot_action(client, parse_chat_command("<Admin> !lookat aim")).startswith("Looking at 0.0 65.0 3.0")
    assert execute_bot_action(client, parse_chat_command("<Admin> !useblock aim")).startswith("Used block 0 65 3 face=2")
    assert execute_bot_action(client, parse_chat_command("<Admin> !dig start aim 5")).startswith("Dig start 0 65 3 face=5")
    assert ("useblock", (0, 65, 3, 2)) in client.calls
    assert ("dig", (0, 65, 3, 5)) in client.calls


def test_bot_actions_are_queued_until_main_loop_executes() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def respawn(self) -> None:
            self.calls.append("respawn")

    bot = BotC()
    bot._handle_console_command("op Admin")
    client = FakeClient()
    command = parse_chat_command("<Admin> !respawn")

    bot._handle_bot_action_command(client, command)
    assert client.calls == []

    bot._run_pending_actions(client)
    assert client.calls == ["respawn"]


def test_direct_mode_queues_control_commands_without_sender_or_op() -> None:
    class FakeClient:
        pass

    bot = BotC(BotConfig(entry_flow="direct"))
    command = parse_chat_command("!respawn", allow_op_without_sender=True)

    bot._handle_bot_action_command(FakeClient(), command)

    queued = bot._actions.get_nowait()
    assert queued.kind == "respawn"
    assert queued.sender is None
    assert bot._outgoing.empty()


def test_owner_command_routes_to_active_managed_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["player"] = "bota"
    command = parse_owner_command("<player> &slot 3")

    bot._route_owner_command(command)
    routed = managed.actions.get_nowait()

    assert routed.kind == "slot"
    assert routed.message == "3"
    assert routed.sender == "player"
    assert bot._outgoing.get_nowait().text == "Queued slot for bota."


def test_ctrl_bot_routes_to_named_managed_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    command = parse_chat_command("<Admin> !ctrl_bot bota start_use")

    message = bot._control_managed_bot(command)
    routed = managed.actions.get_nowait()

    assert "Queued start_use" in message
    assert routed.kind == "start_use"
    assert routed.sender == "Admin"


def test_ctrl_bot_routes_auto_to_named_managed_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    command = parse_chat_command("<Admin> !ctrl_bot bota auto run eat")

    message = bot._control_managed_bot(command)
    routed = managed.actions.get_nowait()

    assert "Queued auto" in message
    assert routed.kind == "auto"
    assert routed.message == "run eat"
    assert routed.sender == "Admin"


def test_ctrl_bot_logout_stops_and_removes_child_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["player"] = "bota"
    command = parse_chat_command("<Admin> !ctrl_bot bota logout")

    message = bot._control_managed_bot(command)

    assert message == "Logout requested for bota."
    assert managed.stop_event.is_set()
    assert "bota" not in bot._managed_bots
    assert "player" not in bot._owner_active_bot


def test_create_bot_creates_child_runner_and_sets_owner_active(monkeypatch) -> None:
    started: list[str] = []

    def fake_start(self: ChildBotRunner) -> None:
        started.append(self.name)

    monkeypatch.setattr(ChildBotRunner, "start", fake_start)
    bot = BotC()
    command = parse_chat_command("<Admin> !create_bot bota player")

    message = bot._create_managed_bot(command)

    assert "Created bot bota" in message
    assert started == ["bota"]
    assert isinstance(bot._managed_bots["bota"], ChildBotRunner)
    assert bot._owner_active_bot["player"] == "bota"


def test_create_bot_debug_logs_queue_and_create(monkeypatch, caplog) -> None:
    def fake_start(self: ChildBotRunner) -> None:
        return None

    class FakeClient:
        pass

    monkeypatch.setattr(ChildBotRunner, "start", fake_start)
    bot = BotC()
    bot._handle_console_command("op Admin")
    command = parse_chat_command("<Admin> !create_bot bota player")

    with caplog.at_level("DEBUG"):
        bot._handle_bot_action_command(FakeClient(), command)
        bot._run_pending_actions(FakeClient())

    assert "create_bot debug queued" in caplog.text
    assert "create_bot debug dequeued" in caplog.text
    assert "create_bot debug registered managed bot" in caplog.text


def test_create_bot_debug_logs_non_op_rejection(caplog) -> None:
    class FakeClient:
        pass

    bot = BotC()
    command = parse_chat_command("<NotOp> !create_bot bota player")

    with caplog.at_level("DEBUG"):
        bot._handle_bot_action_command(FakeClient(), command)

    assert "create_bot debug rejected before queue" in caplog.text
    assert bot._outgoing.get_nowait().text == "Only local-op players can control BotC."


def test_create_bot_allows_chinese_owner(monkeypatch) -> None:
    started: list[str] = []

    def fake_start(self: ChildBotRunner) -> None:
        started.append(self.name)

    monkeypatch.setattr(ChildBotRunner, "start", fake_start)
    bot = BotC()
    command = parse_chat_command("<Admin> !create_bot bota 中文名")

    message = bot._create_managed_bot(command)

    assert "Created bot bota" in message
    assert started == ["bota"]
    assert bot._managed_bots["bota"].owner == "中文名"
    assert bot._owner_active_bot["中文名"] == "bota"


def test_create_rbot_creates_operator_only_child_runner(monkeypatch) -> None:
    started: list[str] = []

    def fake_start(self: ChildBotRunner) -> None:
        started.append(self.name)

    monkeypatch.setattr(ChildBotRunner, "start", fake_start)
    bot = BotC()
    command = parse_chat_command("<Admin> !create_rbot botr")

    message = bot._create_managed_bot(command)

    assert message == "Created operator bot botr. Use !ctrl_bot botr <operation>."
    assert started == ["botr"]
    assert bot._managed_bots["botr"].owner == ""
    assert "admin" not in bot._owner_active_bot


def test_ctrl_bot_can_control_operator_only_rbot() -> None:
    bot = BotC()
    managed = ChildBotRunner("botr", "", BotConfig(username="botr"))
    bot._managed_bots["botr"] = managed
    command = parse_chat_command("<Admin> !ctrl_bot botr start_use")

    message = bot._control_managed_bot(command)
    routed = managed.actions.get_nowait()

    assert message == "Queued start_use for botr."
    assert routed.kind == "start_use"


def test_chinese_owner_can_route_amp_commands() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "中文名", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["中文名"] = "bota"
    command = parse_owner_command("<中文名> &slot 3")

    assert command is not None
    assert command.sender == "中文名"
    bot._route_owner_command(command)
    routed = managed.actions.get_nowait()
    assert routed.kind == "slot"
    assert routed.message == "3"


def test_owner_cannot_switch_to_operator_only_rbot() -> None:
    bot = BotC()
    managed = ChildBotRunner("botr", "", BotConfig(username="botr"))
    bot._managed_bots["botr"] = managed
    switch = parse_owner_command("<player> &switch botr")

    bot._route_owner_command(switch)

    assert bot._outgoing.get_nowait().text == "botr is operator-only; use !ctrl_bot botr <operation>."
    assert "player" not in bot._owner_active_bot
    assert managed.actions.empty()


def test_owner_cannot_switch_to_someone_elses_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "owner", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    switch = parse_owner_command("<player> &switch bota")

    bot._route_owner_command(switch)

    assert bot._outgoing.get_nowait().text == "You do not own bota."
    assert "player" not in bot._owner_active_bot


def test_repeated_owner_commands_are_not_swallowed() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["player"] = "bota"
    command = parse_owner_command("<player> &start_use")

    bot._route_owner_command(command)
    bot._route_owner_command(command)

    assert managed.actions.get_nowait().kind == "start_use"
    assert managed.actions.get_nowait().kind == "start_use"


def test_owner_auto_routes_to_active_child_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["player"] = "bota"
    command = parse_owner_command("<player> &auto save eat slot 1; wait 1; release_use")

    bot._route_owner_command(command)
    routed = managed.actions.get_nowait()

    assert routed.kind == "auto"
    assert routed.message == "save eat slot 1; wait 1; release_use"
    assert bot._outgoing.get_nowait().text == "Queued auto for bota."


def test_owner_logout_stops_active_child_bot() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["player"] = "bota"
    command = parse_owner_command("<player> &logout")

    bot._route_owner_command(command)

    assert managed.stop_event.is_set()
    assert "bota" not in bot._managed_bots
    assert "player" not in bot._owner_active_bot
    assert bot._outgoing.get_nowait().text == "Logout requested for bota."


def test_squad_create_status_role_and_stop() -> None:
    bot = BotC()
    bota = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    botb = ChildBotRunner("botb", "player", BotConfig(username="botb"))
    bota.ready = True
    botb.ready = True
    bot._managed_bots["bota"] = bota
    bot._managed_bots["botb"] = botb

    create = bot._squads.handle_command(ChatCommand("squad", "create alpha bota botb", "Admin", ""), object())
    role = bot._squads.handle_command(ChatCommand("squad", "role alpha botb guard", "Admin", ""), object())
    status = bot._squads.handle_command(ChatCommand("squad", "status alpha", "Admin", ""), object())
    stop = bot._squads.handle_command(ChatCommand("squad", "stop alpha", "Admin", ""), object())

    assert "Created squad alpha" in create
    assert role == "Set botb role=guard in squad alpha."
    assert "botb:guard:ready" in status
    assert stop == "Stopped squad alpha."
    assert bota.actions.get_nowait().kind == "stop"
    assert botb.actions.get_nowait().kind == "stop"


def test_squad_pve_assigns_attackable_targets_and_skips_invalid() -> None:
    class Entity:
        def __init__(self, entity_id: int, entity_type: int, position: tuple[float, float, float]) -> None:
            self.entity_id = entity_id
            self.entity_type = entity_type
            self.position = position
            self.dead = False
            self.is_player = False
            self.is_crystal = False

        def distance_to(self, position: tuple[float, float, float]) -> float:
            return sum((self.position[i] - position[i]) ** 2 for i in range(3)) ** 0.5

    class Entities:
        entities = {
            7: Entity(7, 49, (1.0, 64.0, 0.0)),
            9: Entity(9, 150, (2.0, 64.0, 0.0)),
            10: Entity(10, 103, (4.0, 64.0, 0.0)),
        }

    class RootClient:
        position = (0.0, 64.0, 0.0)
        entities = Entities()

    class ChildClient:
        def __init__(self, position: tuple[float, float, float]) -> None:
            self.position = position

    bot = BotC()
    for name, pos in {"bota": (0.0, 64.0, 0.0), "botb": (0.0, 64.0, 0.0), "botc": (8.0, 64.0, 0.0)}.items():
        managed = ChildBotRunner(name, "player", BotConfig(username=name))
        managed.ready = True
        managed.current_client = ChildClient(pos)
        bot._managed_bots[name] = managed

    bot._squads.handle_command(ChatCommand("squad", "create alpha bota botb botc", "Admin", ""), RootClient())
    message = bot._squads.handle_command(ChatCommand("squad", "pve alpha radius:16", "Admin", ""), RootClient())

    queued = [bot._managed_bots[name].actions.get_nowait() for name in ("bota", "botb", "botc")]
    queued_targets = {command.message.split()[0] for command in queued}
    assert "PVE enabled" in message
    assert "7" not in queued_targets
    assert {command.kind for command in queued} <= {"attack_entity", "follow_entity"}
    assert "9" in queued_targets
    assert "10" in queued_targets


def test_squad_add_remove_disband_target_and_pve_options() -> None:
    class RootClient:
        position = (0.0, 64.0, 0.0)

        class Entities:
            entities: dict[int, object] = {}

        entities = Entities()

    bot = BotC()
    for name in ("bota", "botb", "botc"):
        managed = ChildBotRunner(name, "player", BotConfig(username=name))
        managed.ready = True
        bot._managed_bots[name] = managed

    create = bot._squads.handle_command(ChatCommand("squad", "create alpha bota botb", "Admin", ""), RootClient())
    add = bot._squads.handle_command(ChatCommand("squad", "add alpha botc", "Admin", ""), RootClient())
    target = bot._squads.handle_command(ChatCommand("squad", "target alpha 42", "Admin", ""), RootClient())
    pve = bot._squads.handle_command(ChatCommand("squad", "pve alpha guard:Steve radius:24 target:nearest", "Admin", ""), RootClient())
    remove = bot._squads.handle_command(ChatCommand("squad", "remove alpha bota", "Admin", ""), RootClient())
    disband = bot._squads.handle_command(ChatCommand("squad", "disband alpha", "Admin", ""), RootClient())

    assert "Created squad alpha" in create
    assert add == "Added botc to squad alpha."
    assert target == "Squad alpha target set to 42."
    assert pve == "Squad alpha PVE enabled with 3 member(s)."
    assert remove == "Removed bota from squad alpha."
    assert disband == "Disbanded squad alpha."
    assert "alpha" not in bot._squads.squads


def test_squad_pve_limits_attackers_skips_not_ready_and_throttles() -> None:
    class Entity:
        def __init__(self, entity_id: int, position: tuple[float, float, float]) -> None:
            self.entity_id = entity_id
            self.entity_type = 150
            self.position = position
            self.dead = False
            self.is_player = False
            self.is_crystal = False

        def distance_to(self, position: tuple[float, float, float]) -> float:
            return sum((self.position[i] - position[i]) ** 2 for i in range(3)) ** 0.5

    class Entities:
        entities = {9: Entity(9, (2.0, 64.0, 0.0))}

    class RootClient:
        position = (0.0, 64.0, 0.0)
        entities = Entities()

    class ChildClient:
        def __init__(self, position: tuple[float, float, float]) -> None:
            self.position = position

    bot = BotC()
    for name, pos in {"bota": (0.0, 64.0, 0.0), "botb": (8.0, 64.0, 0.0), "botc": (8.0, 64.0, 0.0)}.items():
        managed = ChildBotRunner(name, "player", BotConfig(username=name))
        managed.ready = True
        managed.current_client = ChildClient(pos)
        bot._managed_bots[name] = managed
    bot._managed_bots["botd"] = ChildBotRunner("botd", "player", BotConfig(username="botd"))

    bot._squads.handle_command(ChatCommand("squad", "create alpha bota botb botc botd", "Admin", ""), RootClient())
    bot._squads.handle_command(ChatCommand("squad", "pve alpha radius:16", "Admin", ""), RootClient())

    first = bot._managed_bots["bota"].actions.get_nowait()
    second = bot._managed_bots["botb"].actions.get_nowait()
    assert first.kind == "attack_entity"
    assert first.message == "9"
    assert second.kind == "follow_entity"
    assert second.message == "9 2.7"
    assert bot._managed_bots["botc"].actions.empty()
    assert bot._managed_bots["botd"].actions.empty()

    bot._squads.tick(RootClient())
    assert bot._managed_bots["bota"].actions.empty()
    assert bot._managed_bots["botb"].actions.empty()


def test_child_action_replies_are_sent_by_root_queue() -> None:
    class FakeClient:
        pass

    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"), status_queue=bot._outgoing)
    command = parse_owner_command("<player> &help")

    managed._execute_action(FakeClient(), command, BotTaskController())

    assert not bot._outgoing.empty()
    reply = bot._outgoing.get_nowait()
    assert reply.command.sender == "player"
    assert "Child controls:" in reply.text
    assert bot._outgoing.empty()


def test_automation_save_stores_parsed_steps() -> None:
    runner = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    command = ChatCommand("auto", "save eat slot 1; start_use; wait 1.5; release_use", "player", "", prefix="&")

    runner._handle_auto_command(command)

    program = runner.programs["eat"]
    assert program.name == "eat"
    assert program.steps == [
        AutomationStep("slot", "1"),
        AutomationStep("start_use", ""),
        AutomationStep("wait", "1.5"),
        AutomationStep("release_use", ""),
    ]
    assert "saved auto eat" in runner.status_queue.get_nowait().text


def test_automation_wait_step_does_not_block_polling() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def select_hotbar_slot(self, slot: int) -> None:
            self.calls.append(("slot", slot))

    runner = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    runner.programs["pause"] = parse_automation_program("pause", "slot 1; wait 10; slot 2")
    runner._handle_auto_command(ChatCommand("auto", "run pause", "player", "", prefix="&"))
    runner.status_queue.get_nowait()
    client = FakeClient()

    runner._tick_automation(client)
    runner._tick_automation(client)
    runner._tick_automation(client)

    assert client.calls == [("slot", 1)]
    assert runner.active_program is not None
    assert runner.active_program.wait_until > 0


def test_automation_run_executes_steps_in_order_and_repeats() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def select_hotbar_slot(self, slot: int) -> None:
            self.calls.append(("slot", slot))

        def release_use_item(self) -> None:
            self.calls.append(("release", None))

    runner = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    runner.programs["cycle"] = parse_automation_program("cycle", "slot 1; release_use")
    runner._handle_auto_command(ChatCommand("auto", "run cycle 2", "player", "", prefix="&"))
    runner.status_queue.get_nowait()
    client = FakeClient()

    for _ in range(5):
        runner._tick_automation(client)

    assert client.calls == [("slot", 1), ("release", None), ("slot", 1), ("release", None)]
    assert runner.active_program is None
    assert "auto cycle finished" in runner.status_queue.get_nowait().text


def test_automation_stop_stops_active_run() -> None:
    runner = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    runner.programs["cycle"] = parse_automation_program("cycle", "slot 1")
    runner._handle_auto_command(ChatCommand("auto", "run cycle", "player", "", prefix="&"))
    assert runner.active_program is not None

    runner._handle_auto_command(ChatCommand("auto", "stop", "player", "", prefix="&"))

    assert runner.active_program is None


def test_automation_rejects_unsafe_programs() -> None:
    unsafe_sources = [
        "__import__ os",
        "exec something",
        "command op awndawd1",
        "botchat hello",
        "say hello",
        "totally_unknown",
        "; ".join(["slot 1"] * 25),
    ]

    for source in unsafe_sources:
        with pytest.raises(ValueError):
            parse_automation_program("bad", source)

    with pytest.raises(ValueError):
        parse_automation_program("bad", "wait 31")
    with pytest.raises(ValueError):
        parse_automation_program("bad", "wait nan")
    with pytest.raises(ValueError):
        parse_automation_program("bad", "x" * 601)


def test_auth_state_detects_register_prompt() -> None:
    state = AuthState()

    update_auth_state(state, ["Please register with /reg <password> <password>"])

    assert state.needs_register
    assert not state.saw_login_prompt


def test_auth_flow_registers_before_login_when_prompted() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.commands: list[str] = []

        def command(self, command: str) -> None:
            self.commands.append(command)

    bot = BotC()
    client = FakeClient()
    state = AuthState(needs_register=True)
    pumped: list[float] = []

    bot._perform_auth_flow(client, BotConfig(password="751225"), state, pumped.append)

    assert client.commands == ["reg 751225 751225", "login 751225"]
    assert pumped == [1.5, 1.5]
    assert state.register_attempted


def test_root_login_sequence_sends_only_login() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.commands: list[str] = []

        def command(self, command: str) -> None:
            self.commands.append(command)

    bot = BotC(BotConfig(password="751225", post_login_delay=0.0))
    client = FakeClient()

    bot._perform_root_login(client)

    assert client.commands == ["login 751225"]


def test_child_auth_flow_registers_before_login_when_prompted() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.commands: list[str] = []

        def command(self, command: str) -> None:
            self.commands.append(command)

    runner = ChildBotRunner("bota", "player", BotConfig(username="bota", password="751225", post_login_delay=0.0))
    state = AuthState(needs_register=True)
    client = FakeClient()

    runner._perform_auth_flow(client, state)

    assert client.commands == ["reg 751225 751225", "login 751225"]
    assert state.register_attempted


def test_auth_flow_logs_in_directly_without_register_prompt() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.commands: list[str] = []

        def command(self, command: str) -> None:
            self.commands.append(command)

    bot = BotC()
    client = FakeClient()
    state = AuthState()

    bot._perform_auth_flow(client, BotConfig(password="751225"), state, lambda _seconds: None)

    assert client.commands == ["login 751225"]


def test_recent_outbound_echo_is_ignored_even_when_truncated() -> None:
    bot = BotC()
    bot._remember_outbound("History(op): !appendhistory <text> | !clearhistory | !system <prompt>")

    assert bot._is_recent_outbound_echo("History(op): !appendhistory <text> | !clearhisto")


def test_server_unknown_command_feedback_reports_pending_command() -> None:
    bot = BotC()
    command = ChatCommand("command", "setblock 1 2 3 minecraft:stone", "Admin", "", prefix="!")

    bot._remember_server_command(command)
    bot._handle_server_command_feedback(["command.unknown.command"])

    reply = bot._outgoing.get_nowait()
    assert reply.command == command
    assert "unknown command" in reply.text
    assert "setblock" in reply.text


def test_unsupported_mcclientmod_command_is_reported() -> None:
    message = execute_bot_action(object(), parse_chat_command("<Admin> !attach"))

    assert "mcclientmod-only" in message


def test_function_commands_are_disabled_for_root_and_owner() -> None:
    message = execute_bot_action(object(), parse_chat_command("<Admin> !function foo"))

    assert "disabled" in message
    assert parse_owner_command("<player> &function foo") is None
    assert parse_owner_command("<player> &function_stop") is None
    assert parse_owner_command("<player> &function_force_stop") is None


def test_task_controller_goto_moves_without_blocking() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.moves: list[tuple[float, float, float, bool]] = []
            self.looks: list[tuple[float, float, bool]] = []

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.looks.append((yaw, pitch, on_ground))

    client = FakeClient()
    controller = BotTaskController()

    message = execute_bot_action(client, parse_chat_command("<Admin> !goto 1 64 0"), controller)
    controller.physics.last_step_time = time.monotonic() - 0.05
    controller.tick(client)

    assert "Goto target set" in message
    assert controller.task == "goto"
    assert client.moves
    assert client.moves[0][3] is True


def test_task_controller_defaults_to_server_authoritative_direct_movement() -> None:
    controller = BotTaskController()

    assert not controller.physics_enabled


def test_movement_observation_keeps_server_visible_but_steps_from_predicted_position() -> None:
    class FakeClient:
        position = (10.0, 64.0, 0.0)
        server_position = (1.0, 64.0, 0.0)
        last_move_sent_at = 2.0
        last_server_position_at = 1.0

    navigator = MovementNavigator()
    observation = navigator.observation(FakeClient())

    assert observation.predicted == (10.0, 64.0, 0.0)
    assert observation.visible == (1.0, 64.0, 0.0)
    assert navigator.origin(FakeClient()) == (10.0, 64.0, 0.0)
    assert navigator.arrival_origin(FakeClient()) == (10.0, 64.0, 0.0)
    assert observation.visible_distance_to((2.0, 64.0, 0.0)) == 1.0


def test_goto_does_not_clear_when_newer_server_correction_is_not_arrived() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (1.0, 64.0, 0.0)
            self.server_position = (0.0, 64.0, 0.0)
            self.last_move_sent_at = 1.0
            self.last_server_position_at = 2.0
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world()
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.task = "goto"
    controller.target = (1.0, 64.0, 0.0)
    controller.stop_distance = 0.45
    controller.physics.last_step_time = time.monotonic() - 0.05

    controller._path_step_towards(client, controller.target, controller.stop_distance, clear_on_arrival=True)

    assert controller.task == "goto"


def test_direct_step_uses_predicted_position_when_server_position_is_stale() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (4.0, 64.0, 0.0)
            self.server_position = (0.0, 64.0, 0.0)
            self.last_move_sent_at = 2.0
            self.last_server_position_at = 1.0
            self.rotation = (0.0, 0.0)
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05

    assert controller._direct_step_to(client, (8.0, 64.0, 0.0))
    assert client.moves[0][0] == pytest.approx(4.2)


def test_direct_step_climbs_one_block_in_two_phases_with_physics_off() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(0, 3), z_range=range(0, 1), y=64)
            self.world.set_block(1, 64, 0, block_state_id(self.world, "stone"))
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05

    assert controller._direct_step_to(client, (1.5, 65.0, 0.5))
    assert client.moves
    assert client.moves[0][0] == pytest.approx(0.5)
    assert client.moves[0][1] == pytest.approx(65.0)
    assert client.moves[0][2] == pytest.approx(0.5)
    assert client.moves[0][3] is False

    controller.physics.last_step_time = time.monotonic() - 0.05
    assert controller._direct_step_to(client, (1.5, 65.0, 0.5))
    assert client.moves[1][0] == pytest.approx(1.5)
    assert client.moves[1][1] == pytest.approx(65.0)
    assert client.moves[1][2] == pytest.approx(0.5)
    assert client.moves[1][3] is True


def test_direct_step_descends_one_block_in_two_phases_with_physics_off() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(0, 2), z_range=range(0, 1), y=64)
            air = block_state_id(self.world, "air")
            stone = block_state_id(self.world, "stone")
            self.world.set_block(1, 63, 0, air)
            self.world.set_block(1, 62, 0, stone)
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05

    assert controller._direct_step_to(client, (1.5, 63.0, 0.5))
    assert client.moves
    assert client.moves[0][0] == pytest.approx(0.5)
    assert client.moves[0][1] == pytest.approx(63.0)
    assert client.moves[0][2] == pytest.approx(0.5)
    assert client.moves[0][3] is False

    controller.physics.last_step_time = time.monotonic() - 0.05
    assert controller._direct_step_to(client, (1.5, 63.0, 0.5))
    assert client.moves[1][0] == pytest.approx(1.5)
    assert client.moves[1][1] == pytest.approx(63.0)
    assert client.moves[1][2] == pytest.approx(0.5)
    assert client.moves[1][3] is True


def test_task_controller_goto_accepts_aim() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(-1, 2), z_range=range(-1, 5), y=65)
            self.world.set_block(0, 65, 3, block_state_id(self.world, "stone"))

    client = FakeClient()
    controller = BotTaskController()

    message = execute_bot_action(client, parse_chat_command("<Admin> !goto aim"), controller)

    assert "Goto target set to 0.0 65.0 3.0" in message
    assert controller.target == (0.0, 65.0, 3.0)


def test_goto_upward_target_does_not_clear_before_stable_landing() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (1.5, 65.35, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(0, 3), z_range=range(-1, 2), y=64)
            self.world.set_block(1, 64, 0, block_state_id(self.world, "stone"))
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.task = "goto"
    controller.target = (1.5, 65.0, 0.5)
    controller.stop_distance = 0.45
    controller.physics.on_ground = False
    controller.physics.last_step_time = time.monotonic() - 0.05

    controller._path_step_towards(client, controller.target, controller.stop_distance, clear_on_arrival=True)

    assert controller.task == "goto"


def test_physics_step_does_not_walk_off_unsupported_edge() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = WorldCache()
            self.world.set_block(0, 63, 0, block_state_id(self.world, "stone"))
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05
    pathfinder = BotAStarPathfinder(client)

    sent = controller._physics_step_to(client, pathfinder, (1.5, 64.0, 0.5), 1.0, 1, (1, 64, 0))

    assert not sent
    assert client.moves == []


def test_path_step_allows_astar_drop_waypoint() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(0, 2), z_range=range(0, 2), y=64)
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.path_state.path = [(0, 62, 1)]
    controller.path_state.target = (0, 62, 1)
    controller.path_state.planned_at = time.monotonic()
    controller.physics.last_step_time = time.monotonic() - 0.05

    result = controller._path_step_towards(client, (0.5, 62.0, 1.5), 0.4)

    assert result
    assert controller.path_state.path == [(0, 62, 1)]


def test_path_step_direct_fallback_for_target_outside_loaded_chunks() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(0, 2), z_range=range(0, 2), y=64)
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05

    result = controller._path_step_towards(client, (85.0, 64.0, -252.0), 0.45)

    assert result
    assert client.moves
    assert client.position != (0.5, 64.0, 0.5)


def test_far_empty_astar_path_skips_local_recovery() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world(x_range=range(-16, 32), z_range=range(-16, 32), y=64)
            self.moves: list[tuple[float, float, float, bool]] = []

        def move_and_look(self, x: float, y: float, z: float, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05
    target = (85.0, 64.0, -252.0)

    waypoint = controller._next_astar_waypoint(client, client.position, target, 0.45)
    result = controller._path_step_towards(client, target, 0.45)

    assert waypoint is None
    assert result
    assert client.moves


def test_fabric_aim_override_is_used_for_goto_and_useblock() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.used: list[tuple[int, int, int, int]] = []

        def use_held_item_on_block(self, x: int, y: int, z: int, *, face: int = 1) -> None:
            self.used.append((x, y, z, face))

    client = FakeClient()
    controller = BotTaskController()
    aim = AimTarget(10, 65, 11, 4, (10.2, 65.0, 11.8))

    message = execute_bot_action(client, ChatCommand("goto", "aim", "Admin", "", aim_target=aim), controller)
    assert "Goto target set to 10.0 65.0 11.0" in message
    assert controller.target == (10.0, 65.0, 11.0)

    assert execute_bot_action(client, ChatCommand("useblock", "aim", "Admin", "", aim_target=aim)) == "Used block 10 65 11 face=4."
    assert client.used == [(10, 65, 11, 4)]


def test_task_controller_rate_limits_fast_ticks() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.moves: list[tuple[float, float, float]] = []

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            pass

    client = FakeClient()
    controller = BotTaskController()
    execute_bot_action(client, parse_chat_command("<Admin> !goto 10 64 0"), controller)

    controller.tick(client)
    controller.tick(client)

    assert len(client.moves) <= 1
    assert client.position[0] <= 0.02


def test_task_controller_goto_uses_astar_around_obstacle() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world()
            self.moves: list[tuple[float, float, float, bool]] = []
            stone = block_state_id(self.world, "stone")
            self.world.set_block(1, 64, 0, stone)
            self.world.set_block(1, 65, 0, stone)

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z, on_ground))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            pass

    client = FakeClient()
    controller = BotTaskController()

    execute_bot_action(client, parse_chat_command("<Admin> !goto 3 64 0"), controller)
    controller.physics.last_step_time = time.monotonic() - 0.05
    controller.tick(client)

    assert client.moves
    assert controller.path_state.path
    assert (1, 64, 0) not in controller.path_state.path


def test_astar_uses_java_bridge_when_available(monkeypatch) -> None:
    class FakeBridge:
        def find_path(self, client, start, goal, **kwargs):
            return [(1.5, 64.0, 0.5), (2.5, 64.0, 0.5)]

    class FakeClient:
        def __init__(self) -> None:
            self.world = flat_test_world()

    import botc.minecraft as minecraft

    monkeypatch.setattr(minecraft, "get_compute_bridge", lambda: FakeBridge())
    pathfinder = BotAStarPathfinder(FakeClient())

    assert pathfinder.find_path((0, 64, 0), (2, 64, 0)) == [(1, 64, 0), (2, 64, 0)]


def test_astar_physics_collision_helpers_use_world_cache() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.world = flat_test_world()
            stone = block_state_id(self.world, "stone")
            self.world.set_block(1, 64, 0, stone)
            self.world.set_block(1, 65, 0, stone)

    pathfinder = BotAStarPathfinder(FakeClient())

    assert pathfinder.physics_ground_y(0.5, 64.0, 0.5) == 64
    assert pathfinder.physics_clear_at(0.5, 64.0, 0.5)
    assert not pathfinder.physics_clear_at(1.5, 64.0, 0.5)
    assert not pathfinder.movement_segment_clear(0.5, 64.0, 0.5, 1.5, 64.0, 0.5)


def test_physics_step_jumps_with_move_and_look() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world()
            self.moves: list[tuple[float, float, float, float, float, bool]] = []
            stone = block_state_id(self.world, "stone")
            self.world.set_block(1, 64, 0, stone)

        def move_and_look(
            self,
            x: float,
            y: float,
            z: float,
            yaw: float,
            pitch: float,
            *,
            on_ground: bool = True,
        ) -> None:
            self.position = (x, y, z)
            self.rotation = (yaw, pitch)
            self.moves.append((x, y, z, yaw, pitch, on_ground))

    client = FakeClient()
    controller = BotTaskController()
    controller.physics.last_step_time = time.monotonic() - 0.05
    pathfinder = BotAStarPathfinder(client)

    sent = controller._physics_step_to(client, pathfinder, (1.5, 65.0, 0.5), 1.0, 1, (1, 65, 0))

    assert sent
    assert client.moves
    assert client.moves[0][5] is False
    assert client.moves[0][1] > 64.0


def test_follow_entity_missing_timeout_clears_task() -> None:
    class EmptyEntities:
        entities: dict[int, object] = {}

    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.entities = EmptyEntities()

    client = FakeClient()
    controller = BotTaskController()
    execute_bot_action(client, parse_chat_command("<Admin> !follow_entity 42"), controller)
    controller.physics.follow_entity_missing_since = time.monotonic() - 3.0

    controller.tick(client)

    assert controller.task is None
    assert controller.target_entity_id is None


def test_server_position_sync_resets_navigation_and_pauses() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.world = flat_test_world()

    client = FakeClient()
    controller = BotTaskController()
    controller.path_state.path = [(1, 64, 0)]
    controller.physics.blocked_ticks = 3
    controller.physics.progress_key = (1, 64, 0)

    controller.note_server_position(client, (0.5, 64.0, 0.5))

    assert controller.path_state.path == []
    assert controller.physics.blocked_ticks == 0
    assert controller.physics.progress_key is None
    assert controller.physics.pause_until > time.monotonic()
    assert controller.physics.on_ground


def test_path_step_does_not_direct_step_when_astar_has_no_path() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.5, 64.0, 0.5)
            self.rotation = (0.0, 0.0)
            self.world = flat_test_world()
            self.moves: list[tuple[float, float, float]] = []
            stone = block_state_id(self.world, "stone")
            for x in (-1, 0, 1):
                for z in (-1, 0, 1):
                    if (x, z) == (0, 0):
                        continue
                    self.world.set_block(x, 64, z, stone)
                    self.world.set_block(x, 65, z, stone)

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            pass

    client = FakeClient()
    controller = BotTaskController()

    assert not controller._path_step_towards(client, (4.5, 64.0, 0.5), 0.45)
    assert client.moves == []


def test_task_controller_follow_entity_and_stop() -> None:
    class Entity:
        entity_id = 7
        dead = False
        name = ""
        is_player = False
        is_crystal = False
        position = (5.0, 64.0, 0.0)

        def distance_to(self, position: tuple[float, float, float]) -> float:
            return abs(self.position[0] - position[0])

    class Entities:
        entities = {7: Entity()}

    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.entities = Entities()
            self.moves: list[tuple[float, float, float]] = []

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            pass

    client = FakeClient()
    controller = BotTaskController()

    assert "Following entity 7" in execute_bot_action(client, parse_chat_command("<Admin> !follow_entity 7"), controller)
    controller.physics.last_step_time = time.monotonic() - 0.05
    controller.tick(client)
    assert client.moves

    assert execute_bot_action(client, parse_chat_command("<Admin> !stop"), controller).startswith("Stopped")
    assert controller.task is None


def test_entity_by_name_uses_player_history_and_uuid_mapping() -> None:
    class Entity:
        dead = False
        entity_id = 3
        uuid = "abc"
        name = ""
        position = (1.0, 64.0, 1.0)

    class Entities:
        def __init__(self) -> None:
            self.entity = Entity()
            self.entities = {3: self.entity}
            self.player_history = {"abc": self.entity}
            self.player_names_by_uuid = {"abc": "TargetPlayer"}

        def by_uuid(self, uuid: str) -> Entity | None:
            return self.entity if uuid == "abc" else None

    class FakeClient:
        def __init__(self) -> None:
            self.entities = Entities()

    assert entity_by_name(FakeClient(), "targetplayer").entity_id == 3


def test_follow_debug_logs_unresolved_players(caplog) -> None:
    class EmptyEntities:
        entities: dict[int, object] = {}
        player_history: dict[str, object] = {}
        player_names_by_uuid: dict[str, str] = {}

    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.entities = EmptyEntities()

    client = FakeClient()
    controller = BotTaskController()
    execute_bot_action(client, parse_chat_command("<Admin> !debug on"), controller)
    execute_bot_action(client, parse_chat_command("<Admin> !follow MissingPlayer"), controller)

    with caplog.at_level("INFO"):
        controller.tick(client)

    assert "follow unresolved player=missingplayer" in caplog.text
    assert "no tracked players" in caplog.text


def test_task_controller_antiafk_and_combat_modes() -> None:
    class Entity:
        def __init__(self, entity_id: int, entity_type: str, position: tuple[float, float, float]) -> None:
            self.entity_id = entity_id
            self.entity_type = 49 if entity_type == "experience_orb" else 150
            self.type_name = f"minecraft:{entity_type}"
            self.dead = False
            self.name = entity_type
            self.position = position
            self.is_player = entity_type == "player"
            self.is_crystal = entity_type == "crystal"

        def distance_to(self, position: tuple[float, float, float]) -> float:
            return sum((self.position[i] - position[i]) ** 2 for i in range(3)) ** 0.5

    class Entities:
        entities = {
            7: Entity(7, "experience_orb", (1.0, 64.0, 0.0)),
            9: Entity(9, "zombie", (2.0, 64.0, 0.0)),
        }

    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.entities = Entities()
            self.calls: list[tuple[str, object]] = []

        def swing(self) -> None:
            self.calls.append(("swing", None))

        def attack(self, entity_id: int) -> None:
            self.calls.append(("attack", entity_id))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            self.calls.append(("look", entity_id if False else None))

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)

    client = FakeClient()
    controller = BotTaskController()

    assert execute_bot_action(client, parse_chat_command("<Admin> !antiafk on"), controller).endswith("enabled.")
    assert execute_bot_action(client, parse_chat_command("<Admin> !pve"), controller).endswith("enabled.")
    controller.tick(client)

    assert ("swing", None) in client.calls
    assert ("attack", 9) in client.calls
    assert ("attack", 7) not in client.calls


def test_pve_attack_filter_rejects_invalid_entity_types() -> None:
    class Entity:
        def __init__(self, entity_type: int, type_name: str = "") -> None:
            self.entity_type = entity_type
            self.type_name = type_name
            self.dead = False

    assert not is_pve_attackable_entity(Entity(49, "minecraft:experience_orb"))
    assert not is_pve_attackable_entity(Entity(71, "minecraft:item"))
    assert not is_pve_attackable_entity(Entity(5, "minecraft:armor_stand"))
    assert not is_pve_attackable_entity(Entity(6, "minecraft:arrow"))
    assert is_pve_attackable_entity(Entity(103, "minecraft:pillager"))
    assert is_pve_attackable_entity(Entity(150, "minecraft:zombie"))


def test_task_controller_collect_and_cpvp_crystal() -> None:
    class Entity:
        def __init__(
            self,
            entity_id: int,
            position: tuple[float, float, float],
            *,
            is_player: bool = False,
            is_crystal: bool = False,
        ) -> None:
            self.entity_id = entity_id
            self.dead = False
            self.name = "Target"
            self.position = position
            self.is_player = is_player
            self.is_crystal = is_crystal

        def distance_to(self, position: tuple[float, float, float]) -> float:
            return sum((self.position[i] - position[i]) ** 2 for i in range(3)) ** 0.5

    class Entities:
        entities = {
            2: Entity(2, (2.0, 64.0, 0.0)),
            45: Entity(45, (3.0, 64.0, 0.0), is_crystal=True),
        }

    class FakeClient:
        def __init__(self) -> None:
            self.position = (0.0, 64.0, 0.0)
            self.entities = Entities()
            self.moves: list[tuple[float, float, float]] = []
            self.attacks: list[int] = []

        def move_to(self, x: float, y: float, z: float, *, on_ground: bool = True) -> None:
            self.position = (x, y, z)
            self.moves.append((x, y, z))

        def look(self, yaw: float, pitch: float, *, on_ground: bool = True) -> None:
            pass

        def attack(self, entity_id: int) -> None:
            self.attacks.append(entity_id)

    client = FakeClient()
    controller = BotTaskController()

    assert "Collect task enabled" in execute_bot_action(client, parse_chat_command("<Admin> !collect 6"), controller)
    controller.physics.last_step_time = time.monotonic() - 0.05
    controller.tick(client)
    assert client.moves

    assert execute_bot_action(client, parse_chat_command("<Admin> !cpvp"), controller).endswith("enabled.")
    controller.tick(client)
    assert client.attacks == [45]


def test_combat_uses_java_bridge_action(monkeypatch) -> None:
    class Action:
        kind = "attack_entity"
        entity_id = 77
        target = None
        reason = "test"

    class FakeBridge:
        def next_combat_action(self, client, *, mode="pve", aggressive=False):
            return Action()

    class FakeClient:
        position = (0.0, 64.0, 0.0)

        def __init__(self) -> None:
            class Entity:
                entity_id = 77
                entity_type = 54
                type_name = "minecraft:zombie"
                dead = False

            class Entities:
                entities = {77: Entity()}

            self.entities = Entities()
            self.attacks: list[int] = []

        def attack(self, entity_id: int) -> None:
            self.attacks.append(entity_id)

    import botc.minecraft as minecraft

    monkeypatch.setattr(minecraft, "get_compute_bridge", lambda: FakeBridge())
    client = FakeClient()
    controller = BotTaskController()
    controller.combat_mode = "pve"
    controller.task = "pve"

    controller._tick_combat(client)

    assert client.attacks == [77]


def test_help_lists_commands_and_splits_for_chat() -> None:
    text = bot_help_text()
    chunks = split_minecraft_messages(text)

    assert "root supports mcclient-style !operation args" in text
    assert "owner uses &operation args" in text
    assert "function is disabled everywhere" in text
    assert len(chunks) == 1
    assert all(len(chunk) <= 220 for chunk in chunks)


def test_history_commands_require_message_except_clear() -> None:
    assert parse_chat_command("<Admin> !appendhistory") is None
    assert parse_chat_command("<Admin> !system") is None
    assert parse_chat_command("<Admin> !clearhistory") is not None


def test_console_op_grants_operator_case_insensitively() -> None:
    bot = BotC()

    assert not bot._is_operator("Some_Player")
    bot._handle_console_command("op Some_Player")

    assert bot._is_operator("some_player")


def test_configured_operators_are_authorized_at_startup() -> None:
    bot = BotC(BotConfig(operators=("Admin",)))

    assert bot._is_operator("admin")


def test_menu_window_with_raw_items_is_clickable_when_parsing_failed() -> None:
    class FakeClient:
        current_window_id = 4
        raw_window_items = b"raw-items"
        window_slots = {}

        def get_open_window_slots(self):
            return {}

    from botc.minecraft import has_clickable_menu_window

    assert has_clickable_menu_window(FakeClient())


def test_console_shutdown_stops_children() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed

    bot._handle_console_command("shutdown")

    assert bot._stop.is_set()
    assert managed.stop_event.is_set()


def test_console_logout_is_shutdown() -> None:
    bot = BotC()

    bot._handle_console_command("logout")

    assert bot._stop.is_set()


def test_console_logout_child_bot_stops_named_child() -> None:
    bot = BotC()
    managed = ChildBotRunner("bota", "player", BotConfig(username="bota"))
    bot._managed_bots["bota"] = managed
    bot._owner_active_bot["player"] = "bota"

    bot._handle_console_command("logout_child_bot bota")

    assert managed.stop_event.is_set()
    assert "bota" not in bot._managed_bots
    assert "player" not in bot._owner_active_bot


def test_console_chat_and_tell_queue_root_actions() -> None:
    bot = BotC()

    bot._handle_console_command("chat hello everyone")
    bot._handle_console_command("tell awndawd1 secret msg")

    chat = bot._actions.get_nowait()
    tell = bot._actions.get_nowait()
    assert chat.prefix == "console"
    assert chat.kind == "botchat"
    assert chat.message == "hello everyone"
    assert tell.prefix == "console"
    assert tell.kind == "command"
    assert tell.message == "tell awndawd1 secret msg"


def test_console_mcclient_command_queues_without_op() -> None:
    bot = BotC()

    bot._handle_console_command("slot 3")

    command = bot._actions.get_nowait()
    assert command.prefix == "console"
    assert command.kind == "slot"
    assert command.message == "3"


def test_console_connect_fabric_queues_without_op() -> None:
    bot = BotC()

    bot._handle_console_command("connect_fabric 127.0.0.1:8765")

    command = bot._actions.get_nowait()
    assert command.prefix == "console"
    assert command.kind == "connect_fabric"
    assert command.message == "127.0.0.1:8765"


def test_console_action_results_are_not_sent_to_minecraft_chat() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def select_hotbar_slot(self, slot: int) -> None:
            self.calls.append(("slot", slot))

    bot = BotC()
    client = FakeClient()
    command = ChatCommand("slot", "3", None, "slot 3", prefix="console")

    bot._execute_bot_action_command(client, command)

    assert client.calls == [("slot", 3)]
    assert bot._outgoing.empty()


def test_run_handles_keyboard_interrupt_without_reraising() -> None:
    class FakeThread:
        def start(self) -> None:
            pass

    class InterruptingBot(BotC):
        def _run_session(self) -> None:
            raise KeyboardInterrupt

    bot = InterruptingBot()
    bot._worker = FakeThread()
    bot._console_worker = FakeThread()

    bot.run()

    assert bot._stop.is_set()


def test_run_session_starts_client_connect(monkeypatch) -> None:
    class StopSession(Exception):
        pass

    class FakeClient:
        instances: list["FakeClient"] = []

        def __init__(self, *args, **kwargs) -> None:
            self.connected_usernames: list[str] = []
            self.handlers: dict[str, object] = {}
            self.connection = None
            self.current_window_id = None
            FakeClient.instances.append(self)

        def on(self, event_name: str, handler) -> None:
            self.handlers[event_name] = handler

        def connect(self, username: str) -> None:
            self.connected_usernames.append(username)
            raise StopSession

    monkeypatch.setattr("botc.minecraft.MinecraftClient", FakeClient)
    bot = BotC(BotConfig(username="bot751225"))

    try:
        bot._run_session()
    except StopSession:
        pass
    else:
        raise AssertionError("_run_session should have reached client.connect")

    assert FakeClient.instances[0].connected_usernames == ["bot751225"]


def test_direct_entry_flow_skips_lblt_login_and_menu(monkeypatch) -> None:
    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            self.handlers: dict[str, object] = {}
            self.connection = None
            self.position = None
            self.closed = False
            self.commands: list[str] = []
            self.polls = 0

        def on(self, event_name: str, handler) -> None:
            self.handlers[event_name] = handler

        def connect(self, username: str) -> None:
            self.username = username

        def poll(self) -> None:
            self.polls += 1
            bot._stop.set()
            raise TimeoutError

        def command(self, command: str) -> None:
            self.commands.append(command)

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr("botc.minecraft.MinecraftClient", FakeClient)
    bot = BotC(BotConfig(username="tester", entry_flow="direct"))

    monkeypatch.setattr(bot, "_perform_root_login", lambda _client: (_ for _ in ()).throw(AssertionError("should not login")))
    monkeypatch.setattr(bot, "_open_server_menu", lambda _client: (_ for _ in ()).throw(AssertionError("should not open menu")))
    monkeypatch.setattr(bot, "_wait_for_menu_and_click", lambda _client: (_ for _ in ()).throw(AssertionError("should not click menu")))

    bot._run_session()

    assert bot._stop.is_set()


def test_reply_worker_passes_online_players_context() -> None:
    holder: dict[str, BotC] = {}

    class FakeDeepSeek:
        def __init__(self) -> None:
            self.contexts: list[str] = []

        def complete(self, message: str, *, sender: str | None = None, runtime_context: str = "") -> str:
            self.contexts.append(runtime_context)
            holder["bot"]._stop.set()
            return "ok"

    bot = BotC(deepseek=FakeDeepSeek())
    holder["bot"] = bot
    bot._online_players_context = "Online players (1): Steve."
    bot._incoming.put(ChatCommand("chat", "who is online?", "Alex", "", prefix="!"))
    bot._reply_worker()

    assert bot.deepseek.contexts == ["Online players (1): Steve."]
    assert bot._outgoing.get_nowait().text == "ok"


def test_disconnect_client_sends_logout_before_close() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str | None]] = []

        def command(self, command: str) -> None:
            self.calls.append(("command", command))

        def close(self) -> None:
            self.calls.append(("close", None))

    client = FakeClient()

    disconnect_client(client, "test")

    assert client.calls == [("command", "logout"), ("close", None)]


def test_disconnect_client_closes_when_logout_fails() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.closed = False

        def command(self, command: str) -> None:
            raise RuntimeError(command)

        def close(self) -> None:
            self.closed = True

    client = FakeClient()

    disconnect_client(client, "test")

    assert client.closed


def test_build_messages_includes_system_additions_and_history() -> None:
    messages = build_messages(
        ["Answer as a PvP helper."],
        [{"role": "user", "content": "remember this"}],
        "new question",
        runtime_context="Online players (2): Alex, Steve.",
    )

    assert messages[0]["role"] == "system"
    assert "Answer as a PvP helper." in messages[0]["content"]
    assert "Online players (2): Alex, Steve." in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "remember this"}
    assert messages[-1] == {"role": "user", "content": "new question"}


def test_safe_reply_collapses_and_truncates_text() -> None:
    reply = minecraft_safe_reply("hello\n\nworld " + "x" * 50, limit=20)

    assert reply == "hello world xxxxx..."
    assert len(reply) <= 20


def test_parse_deepseek_reply() -> None:
    response = json.dumps({"choices": [{"message": {"content": " ok "}}]})

    assert parse_deepseek_reply(response) == "ok"


def test_choose_menu_slot_uses_configured_slot() -> None:
    class Slot:
        def __init__(self, empty: bool) -> None:
            self.is_empty = empty

    assert choose_menu_slot({13: Slot(False), 12: Slot(False)}, 13) == 13
    assert choose_menu_slot({13: Slot(True), 12: Slot(False), 15: Slot(False)}, 13) == 13
    assert choose_menu_slot({}, 13) == 13


def test_wait_for_menu_ignores_player_inventory_window_zero() -> None:
    class Slot:
        is_empty = False

    class FakeClient:
        def __init__(self) -> None:
            self.current_window_id = 0
            self.clicks: list[int] = []
            self.polls = 0

        def poll(self) -> None:
            self.polls += 1
            if self.polls == 2:
                self.current_window_id = 1
            raise TimeoutError

        def get_open_window_slots(self):
            return {39: Slot()} if self.current_window_id == 0 else {13: Slot()}

        def click_menu_slot(self, slot: int) -> None:
            self.clicks.append(slot)

    bot = BotC(BotConfig(menu_timeout=0.5))
    client = FakeClient()

    bot._wait_for_menu_and_click(client)

    assert client.clicks == [13]
