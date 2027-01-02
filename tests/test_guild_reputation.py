"""#822: the reputation of Star Citizen 5.0.0's career board missions.

They give two rewards, one with the faction and one with its guild, whose
amounts are in two folders the generator did not read, so the missions showed
no reputation at all. The real ``main()`` runs over a small records tree: the
title has the faction's amount, MISSION DETAILS both on each rank's line.

Also the rest of #822: the contracts the scan never read (a Career handler's
intro contracts, a LinearSeries handler's, a title only the handler names),
which reward is the faction's (affinity beside it, one given on another
outcome, two in one scope), and old pu_missions records whose title a
contract generator names.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from src.utils.pak_extractor import DATAFORGE_KEEP_SUBPATHS, DATAFORGE_RECORDS_SUBPATH

pytestmark = [pytest.mark.unit, pytest.mark.regression]

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate_enhancements_ini.py"
_GUILD = "2388f501-10f0-4d99-87be-1d949fd62236"
_FACTION = "d31bd373-35ab-4ea4-b0a7-0ccc867ef082"
_AFFINITY = "f340b011-c40c-4229-b9c1-ce6a3eb1df77"

# The reward records, by folder: (id, amount).
_REWARDS = {
    "missionrewards_reputation": [("old", 75), ("loss", -30)],
    "factionreprewardvalues": [("faction_hard", 400), ("faction_easy", 100), ("small", 50)],
    "guildreprewardvalues": [("guild_hard", 200), ("guild_easy", 110)],
}


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location(
        "generate_enhancements_ini_guild_rep_test", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _results(rewards) -> str:
    """Reputation results; a reward is ``(scope, id)`` or ``(scope, id, flags)``."""
    out = []
    for scope, reward, *flags in rewards:
        flag_xml = ""
        if flags:
            flag_xml = "<missionResults>" + "".join(
                f'<Bool value="{f}" />' for f in flags[0]) + "</missionResults>"
        out.append("<ContractResult_LegacyReputation>" + flag_xml
                   + f'<contractResultReputationAmounts reputationScope="{scope}" '
                   f'reward="{reward}" /></ContractResult_LegacyReputation>')
    return "".join(out)


def _contract(name: str, *rewards, tag: str = "CareerContract", title: bool = True) -> str:
    strings = (f'<ContractStringParam param="Title" value="@{name}_title" />'
               f'<ContractStringParam param="Description" value="@{name}_desc" />'
               if title else "")
    return f'<{tag} debugName="CB_{name}">{strings}{_results(rewards)}</{tag}>'


def _board(*contracts: str) -> str:
    return ('<ContractGeneratorHandler_Career debugName="Board">'
            + "".join(contracts) + "</ContractGeneratorHandler_Career>")


def _generate(gen, tmp_path, *contracts: str, handlers: str = "", pu: str = "",
              extra_loc: str = "") -> dict[str, str]:
    """The mission INI of a real run over *contracts* (in one Career
    handler) and *handlers*, with *pu* as a pu_missions record, by loc key."""
    forge = tmp_path / "dataforge"
    records = forge / DATAFORGE_RECORDS_SUBPATH
    for folder, rewards in _REWARDS.items():
        (records / "reputation" / "rewards" / folder).mkdir(parents=True)
        for ref, amount in rewards:
            (records / "reputation" / "rewards" / folder / f"{ref}.xml").write_text(
                f'<SReputationRewardAmount reputationAmount="{amount}" __ref="{ref}" />',
                encoding="utf-8")
    contracts_dir = records / "contracts" / "contractgenerator"
    contracts_dir.mkdir(parents=True)
    (contracts_dir / "board.xml").write_text(
        "<ContractGenerator>" + (_board(*contracts) if contracts else "")
        + handlers + "</ContractGenerator>", encoding="utf-8")
    if pu:
        pu_dir = records / "missionbroker" / "pu_missions"
        pu_dir.mkdir(parents=True)
        (pu_dir / "old.xml").write_text(pu, encoding="utf-8")
    base_ini = tmp_path / "cache" / "base.ini"
    base_ini.parent.mkdir()
    base_ini.write_text("haul_title=Big Haul\nhaul_desc=Haul it.\n" + extra_loc,
                        encoding="utf-8")
    gen.main(base_ini, forge, categories={"mission_rewards"}, max_workers=1)
    text = (base_ini.parent / "mission_rewards_enhancements.ini").read_text(encoding="utf-8")
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def test_title_has_the_factions_and_the_details_both(gen, tmp_path):
    """The guild's reward comes first in the file, as in the game's."""
    out = _generate(gen, tmp_path, _contract(
        "haul", (_GUILD, "guild_hard"), (_FACTION, "faction_hard")))
    assert out["haul_title"] == "Big Haul <EM4>[400 Rep]</EM4>"
    assert "<EM4>Rep:</EM4> 400 | <EM4>Guild:</EM4> 200 Rep" in out["haul_desc"]


def test_a_guild_reward_from_the_faction_folder_is_the_guilds(gen, tmp_path):
    """Three missions on LIVE 5.0.0 do this; only the scope tells."""
    out = _generate(gen, tmp_path, _contract(
        "haul", (_GUILD, "faction_easy"), (_FACTION, "faction_hard")))
    assert out["haul_title"].endswith("[400 Rep]</EM4>")
    assert "<EM4>Guild:</EM4> 100 Rep" in out["haul_desc"]


def test_missions_sharing_a_text_show_each_ranks_guild_beside_it(gen, tmp_path):
    """The guild's amount sits on each variant's own line."""
    out = _generate(
        gen, tmp_path,
        _contract("haul", (_GUILD, "guild_hard"), (_FACTION, "faction_hard")),
        _contract("haul", (_GUILD, "guild_easy"), (_FACTION, "faction_easy")))
    assert out["haul_title"].endswith("[100\u2013400 Rep]</EM4>")
    assert "<EM4>Tier 1:</EM4> 100 Rep | <EM4>Guild:</EM4> 110 Rep" in out["haul_desc"]
    assert "<EM4>Tier 2:</EM4> 400 Rep | <EM4>Guild:</EM4> 200 Rep" in out["haul_desc"]
    assert out["haul_desc"].count("Guild:") == 2


def test_a_mission_with_no_guild_reward_is_as_before(gen, tmp_path):
    out = _generate(gen, tmp_path, _contract("haul", (_FACTION, "old"), (_FACTION, "loss")))
    assert out["haul_title"].endswith("[75 Rep]</EM4>")
    assert "<EM4>Failure Penalty:</EM4> -30 Rep" in out["haul_desc"]
    assert "Guild" not in out["haul_desc"]


def test_the_cache_keeps_every_folder_the_generator_reads(gen):
    for folder in gen.REPUTATION_REWARD_FOLDERS:
        assert f"reputation/rewards/{folder}" in DATAFORGE_KEEP_SUBPATHS


def test_affinity_beside_the_factions_is_not_taken_for_it(gen, tmp_path):
    """A Citizens for Prosperity repair job lists affinity 100 first and
    gives its faction 400: it showed 100 (#822)."""
    out = _generate(gen, tmp_path, _contract(
        "haul", (_AFFINITY, "faction_easy"), (_FACTION, "faction_hard")))
    assert out["haul_title"] == "Big Haul <EM4>[400 Rep]</EM4>"


def test_affinity_alone_is_the_contracts_reputation(gen, tmp_path):
    """Klescher's and Miles Eckhart's contracts give only affinity."""
    out = _generate(gen, tmp_path, _contract("haul", (_AFFINITY, "faction_easy")))
    assert out["haul_title"] == "Big Haul <EM4>[100 Rep]</EM4>"


def test_a_reward_not_given_on_success_is_no_success_reward(gen, tmp_path):
    """Flags all off (never given) or only on another outcome (Vaughn's
    EliminateSpecific gives its 100 on the third)."""
    out = _generate(gen, tmp_path, _contract(
        "haul", (_FACTION, "faction_easy", "00000"), (_FACTION, "faction_hard", "00100"),
        (_FACTION, "small", "10000")))
    assert out["haul_title"] == "Big Haul <EM4>[50 Rep]</EM4>"


def test_two_success_rewards_in_one_scope_add_up(gen, tmp_path):
    out = _generate(gen, tmp_path, _contract(
        "haul", (_FACTION, "faction_hard"), (_FACTION, "small")))
    assert out["haul_title"] == "Big Haul <EM4>[450 Rep]</EM4>"


def test_a_career_handlers_intro_contracts_are_read(gen, tmp_path):
    out = _generate(gen, tmp_path, handlers=(
        '<ContractGeneratorHandler_Career debugName="Board"><introContracts>'
        + _contract("haul", (_GUILD, "guild_easy"), (_FACTION, "faction_easy"), tag="Contract")
        + "</introContracts></ContractGeneratorHandler_Career>"))
    assert out["haul_title"] == "Big Haul <EM4>[100 Rep]</EM4>"
    assert "<EM4>Rep:</EM4> 100 | <EM4>Guild:</EM4> 110 Rep" in out["haul_desc"]


def test_a_linear_series_handlers_contracts_are_read(gen, tmp_path):
    out = _generate(gen, tmp_path, handlers=(
        '<ContractGeneratorHandler_LinearSeries debugName="Chain"><contracts>'
        + _contract("haul", (_FACTION, "faction_hard"), tag="Contract")
        + "</contracts></ContractGeneratorHandler_LinearSeries>"))
    assert out["haul_title"] == "Big Haul <EM4>[400 Rep]</EM4>"


def test_a_title_only_the_handler_names_is_read(gen, tmp_path):
    """The Verified Bounties and Adagio's lawful salvage have theirs there."""
    out = _generate(gen, tmp_path, handlers=(
        '<ContractGeneratorHandler_Career debugName="Board"><contractParams>'
        '<ContractStringParam param="Title" value="@haul_title" />'
        '<ContractStringParam param="Description" value="@haul_desc" />'
        "</contractParams><contracts>"
        + _contract("haul", (_GUILD, "guild_hard"), (_FACTION, "faction_hard"), title=False)
        + "</contracts></ContractGeneratorHandler_Career>"))
    assert out["haul_title"] == "Big Haul <EM4>[400 Rep]</EM4>"


def _pu_record(ref: str, title: str) -> str:
    return (f'<MissionBrokerEntry.Old notForRelease="0" __ref="{ref}" '
            f'title="@{title}" description="@old_desc">'
            "<missionResultReputationRewards><SReputationAmountListParams>"
            f'<SReputationAmountParams reputationScope="{_FACTION}" reward="faction_easy" />'
            "</SReputationAmountListParams></missionResultReputationRewards>"
            "</MissionBrokerEntry.Old>")


def _unreleased(title: str) -> str:
    return ('<ContractGeneratorHandler_Career debugName="Rehire" notForRelease="1">'
            f'<CareerContract debugName="CB_rehire" notForRelease="1">'
            f'<ContractStringParam param="Title" value="@{title}" />'
            "</CareerContract></ContractGeneratorHandler_Career>")


def test_an_old_record_does_not_tag_a_contract_generators_title(gen, tmp_path):
    """Vaughn's rehire: its contracts are not for release, and the old
    pu_missions record with its title gave it 250 Rep (#822)."""
    loc = "rehire_title=Another Chance\nold_desc=Old.\n"
    out = _generate(gen, tmp_path, handlers=_unreleased("rehire_title"),
                    pu=_pu_record("old-ref", "rehire_title"), extra_loc=loc)
    assert "Rep" not in out.get("rehire_title", "")


def test_an_offered_record_still_tags_it(gen, tmp_path):
    loc = "rehire_title=Another Chance\nold_desc=Old.\n"
    legacy = ('<ContractGeneratorHandler_Legacy debugName="Haul" notForRelease="0">'
              '<legacyContracts><ContractLegacy notForRelease="0" '
              'missionBrokerEntry="old-ref" /></legacyContracts>'
              "</ContractGeneratorHandler_Legacy>")
    out = _generate(gen, tmp_path, handlers=_unreleased("rehire_title") + legacy,
                    pu=_pu_record("old-ref", "rehire_title"), extra_loc=loc)
    assert out["rehire_title"].endswith("[100 Rep]</EM4>")


def _old_list(*contracts: str) -> str:
    """An older handler, off the guild board, still offering its contracts."""
    return ('<ContractGeneratorHandler_List debugName="Old"><contracts>'
            + "".join(contracts) + "</contracts></ContractGeneratorHandler_List>")


def test_an_older_handlers_reputation_is_left_off_a_board_title(gen, tmp_path):
    """The Verified Bounties: the old Stanton bounties share the title and
    read 500-16,000 Rep (#822)."""
    out = _generate(
        gen, tmp_path,
        _contract("haul", (_GUILD, "guild_easy"), (_FACTION, "faction_easy")),
        handlers=_old_list(_contract("haul", (_FACTION, "faction_hard"), tag="Contract")))
    assert out["haul_title"] == "Big Haul <EM4>[100 Rep]</EM4>"
    assert "400" not in out["haul_desc"]


def test_a_handler_on_the_career_board_is_a_board_one(gen, tmp_path):
    """Its availability says so, with no guild reward to go by."""
    board = ('<ContractGeneratorHandler_List debugName="Board">'
             '<defaultAvailability missionBoardAvailability="Career" /><contracts>'
             + _contract("haul", (_FACTION, "faction_easy"), tag="Contract")
             + "</contracts></ContractGeneratorHandler_List>")
    out = _generate(gen, tmp_path, handlers=board + _old_list(
        _contract("haul", (_FACTION, "faction_hard"), tag="Contract")))
    assert out["haul_title"] == "Big Haul <EM4>[100 Rep]</EM4>"


def test_without_a_board_mission_both_handlers_count(gen, tmp_path):
    out = _generate(gen, tmp_path, handlers=_old_list(
        _contract("haul", (_FACTION, "faction_easy"), tag="Contract"),
        _contract("haul", (_FACTION, "faction_hard"), tag="Contract")))
    assert out["haul_title"].endswith("[100\u2013400 Rep]</EM4>")


def test_a_board_missions_details_replace_an_old_records(gen, tmp_path):
    """The Bounty Hunters Guild certifications: the old pu_missions record
    with the same description wrote its Rep: 50 first (#822)."""
    loc = "old_title=Old Haul\nold_desc=Haul it.\n"
    board = ('<CareerContract debugName="CB_cert">'
             '<ContractStringParam param="Title" value="@haul_title" />'
             '<ContractStringParam param="Description" value="@old_desc" />'
             + _results([(_GUILD, "guild_hard"), (_FACTION, "faction_hard")])
             + "</CareerContract>")
    out = _generate(gen, tmp_path, board, pu=_pu_record("old-ref", "old_title"),
                    extra_loc=loc)
    assert "<EM4>Rep:</EM4> 400 | <EM4>Guild:</EM4> 200 Rep" in out["old_desc"]
    assert "100" not in out["old_desc"]


def test_the_scope_records_say_which_scope_is_which(gen, tmp_path):
    scopes = tmp_path / "scopes"
    scopes.mkdir()
    (scopes / "g.xml").write_text(
        '<SReputationScopeParams.G scopeName="Guild" __ref="g-ref" />', encoding="utf-8")
    (scopes / "a.xml").write_text(
        '<SReputationScopeParams.A scopeName="Affinity" __ref="a-ref"><standingMap>'
        '<standings><Reference value="s1" /></standings></standingMap>'
        "</SReputationScopeParams.A>", encoding="utf-8")
    read = gen.read_reputation_scopes(scopes)
    assert read.guild == {"g-ref"} and read.affinity == {"a-ref"}
    assert read.standing_scope == {"s1": "a-ref"}
    # A cache without them: the 5.0.0 scopes.
    empty = gen.read_reputation_scopes(tmp_path / "none")
    assert empty.guild == {_GUILD} and empty.affinity == {_AFFINITY}


def test_the_cache_keeps_the_scope_records():
    assert "reputation/scopes" in DATAFORGE_KEEP_SUBPATHS
