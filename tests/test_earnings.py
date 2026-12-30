"""What a play session earned and spent (``src/utils/earnings.py``): the wallet's
rises and falls, the missions and sales in Game.log, and what each rise was for."""
from __future__ import annotations

import dataclasses
import json

import pytest

from src.utils.earnings import (
    BREAK_S, CARGO, CLAIM, ENDED, ITEM, MISSION, NONE, OTHER, PAID_AFTER_S, WAITING,
    EarningsSummary, EarningsTracker, Mission, MissionLogTail, Move, Trade, income, mission_name,
    payouts, spending,
)
from src.utils.sc_telemetry import GameInfo, PlayerState, TelemetrySnapshot

T0 = 1_780_000_000.0


def seen(wallet, state="in_game", name="Pilot", shard=""):
    return TelemetrySnapshot(player=PlayerState(name=name, wallet=wallet),
                             game=GameInfo(state=state, shard=shard))


@pytest.fixture
def tracker():
    """A session that began with 1,000 aUEC."""
    made = EarningsTracker()
    made.start(T0)
    made.see(seen(1_000), T0)
    return made


def figures(tracker):
    now = tracker.summary()
    return now.earned, now.spent, now.net


# -- the money -----------------------------------------------------------------

def test_a_wallet_that_goes_up_is_earned_and_down_is_spent(tracker):
    for step, wallet in enumerate((1_500, 1_501, 1_200, 1_199), start=1):
        assert tracker.see(seen(wallet), T0 + step)
    assert not tracker.see(seen(1_199), T0 + 5)
    assert figures(tracker) == (501, 302, 199)
    assert tracker.summary().wallet == 1_199


def test_a_wallet_of_0_is_one_the_game_does_not_know(tracker):
    """The feed leaves it out as a 0, which must not spend and earn it all."""
    tracker.see(seen(0), T0 + 1)
    assert tracker.summary().wallet is None
    tracker.see(seen(1_000), T0 + 2)
    assert figures(tracker) == (0, 0, 0)


@pytest.mark.parametrize("state", ["loading", "front_end", None])
def test_only_what_the_game_says_while_in_it_counts(tracker, state):
    tracker.see(seen(9_000, state), T0 + 1)
    assert figures(tracker) == (0, 0, 0)
    assert tracker.summary().state == WAITING


def test_money_that_moved_during_a_crash_is_counted_when_the_player_is_back(tracker):
    tracker.see(None, T0 + 1)
    tracker.see(seen(1_700), T0 + BREAK_S - 60)
    assert figures(tracker) == (700, 0, 700)


@pytest.mark.parametrize("there, earned", [
    ({"name": "Other"}, 0),
    ({"shard": "ptu_use1b_2_020"}, 0),          # the PTU, with a wallet of its own
    ({"shard": "pub_euw1a_2_020"}, 9_000),      # only another server
    ({"shard": "local_shard"}, 9_000),          # which says nothing, as no name does
    ({"name": ""}, 9_000)])
def test_only_what_the_same_wallet_gets_is_earned(tracker, there, earned):
    """After a restart too, for which the character's name is not saved."""
    tracker.see(seen(1_000, shard="pub_apse2a_1_030"), T0 + 1)
    saved = json.dumps(tracker.dump())
    assert "Pilot" not in saved
    for one in (tracker, EarningsTracker(json.loads(saved))):
        one.see(seen(10_000, **there), T0 + 60)
        one.see(seen(10_010, **there), T0 + 61)
        assert figures(one) == (earned + 10, 0, earned + 10)


def test_nothing_counts_without_a_session():
    tracker = EarningsTracker()
    assert not tracker.see(seen(1_000), T0)
    assert not tracker.see(seen(2_000), T0 + 1)
    summary = tracker.summary()
    assert (summary.state, summary.wallet, summary.earned) == (NONE, 2_000, 0)
    tracker.start(T0 + 2)
    tracker.see(seen(2_500), T0 + 3)
    assert figures(tracker) == (0, 0, 0)        # what was there as it began is no income


# -- the time ------------------------------------------------------------------

def play(tracker, start, seconds, wallet=1_000):
    for step in range(int(seconds) + 1):
        tracker.see(seen(wallet), start + step)


def test_time_counts_in_the_game_alone(tracker):
    play(tracker, T0, 100)
    tracker.see(seen(1_000, "front_end"), T0 + 101)
    tracker.see(seen(1_000, "front_end"), T0 + 400)
    play(tracker, T0 + 500, 20)
    assert tracker.summary().seconds == pytest.approx(120)


def test_a_pc_that_slept_was_not_played_on(tracker):
    tracker.see(seen(1_000), T0 + 1_000)
    assert tracker.summary().seconds == 10


def test_the_rate_waits_until_there_is_something_to_go_by(tracker):
    play(tracker, T0, 299, 2_000)
    assert tracker.summary().per_hour is None
    play(tracker, T0 + 300, 0, 2_000)
    assert tracker.summary().per_hour == 12_000


# -- where it begins and ends --------------------------------------------------

def test_a_long_break_ends_the_session_and_keeps_its_figures(tracker):
    tracker.see(seen(1_400), T0 + 1)
    assert not tracker.see(None, T0 + 1 + 1_800)
    assert tracker.summary().state == WAITING
    assert tracker.see(None, T0 + 1 + 1_801)
    assert tracker.summary().state == ENDED
    tracker.see(seen(9_000), T0 + 1 + 1_802)
    assert figures(tracker) == (400, 0, 400)


def test_at_login_it_starts_by_itself_only_when_asked_to():
    for asked in (False, True):
        tracker = EarningsTracker()
        tracker.see(seen(5, "front_end"), T0, asked)
        assert not tracker.running
        assert tracker.see(seen(5), T0 + 1, asked) is asked
        assert tracker.running is asked


def test_a_session_that_was_stopped_stays_so_until_the_next_login(tracker):
    tracker.stop(T0 + 0.5)
    tracker.see(seen(1_000), T0 + 1, True)
    tracker.see(None, T0 + 2, True)                     # the feed gone for a moment
    tracker.see(seen(1_000), T0 + 61, True)
    assert not tracker.running
    tracker.see(seen(1_000, "front_end"), T0 + 62, True)
    tracker.see(seen(1_000), T0 + 63, True)
    assert tracker.running
    tracker.stop(T0 + 63.5)
    tracker.see(seen(1_000), T0 + 63 + 60.5, True)      # and gone for longer
    assert tracker.running


def test_a_login_leaves_the_session_that_runs_alone(tracker):
    tracker.see(seen(1_300), T0 + 1, True)
    tracker.see(seen(1_300, "front_end"), T0 + 2, True)
    tracker.see(seen(1_300), T0 + 90, True)
    assert figures(tracker) == (300, 0, 300)


def test_a_restart_of_smart_citizen_goes_on_with_it(tracker):
    tracker.see(seen(1_500), T0 + 1)
    tracker.see(seen(1_400), T0 + 2)
    tracker.add_missions([Mission("a", "Haul", T0 + 1, T0 - 300), Mission("b", "", T0 + 900)])
    tracker.add_trades([Trade(ITEM, 50, T0 + 59, "item_Name_Ale")])
    tracker.see(seen(1_400), T0 + 3)
    saved = json.dumps(tracker.dump())
    late = EarningsTracker(json.loads(saved))
    late.see(seen(9_000), T0 + 3 + 1_801)               # after a long break it ends here too
    assert late.summary() == dataclasses.replace(tracker.summary(), state=ENDED, wallet=9_000)
    assert late.dump()["ended_at"] == T0 + 3 + BREAK_S  # not when that was found out
    again = EarningsTracker(json.loads(saved))
    again.see(seen(1_450), T0 + 60)
    assert figures(again) == (550, 100, 450)
    assert again.summary() == dataclasses.replace(
        tracker.summary(), wallet=1_450, earned=550, moves=(
            *tracker.summary().moves, Move(50, T0 + 60, again.summary().seconds)),
        payouts=again.summary().payouts)
    assert titles(again.summary().payouts) == [
        (("",), None), (("item_Name_Ale",), 50), (("Haul",), 500)]


def test_a_session_saved_before_there_were_sales_is_read(tracker):
    saved = tracker.dump()
    del saved["trades"]
    assert EarningsTracker(saved).running


@pytest.mark.parametrize("saved", [
    None, {}, [], "x", {"version": 99}, {"version": 1}, {"version": 1, "started_at": "soon"},
    {"version": 1, "started_at": 1.0, "moves": [3], "missions": []},
    {"version": 1, "started_at": 1.0, "moves": [], "missions": [], "from_later": 1}])
def test_a_saved_session_that_cannot_be_read_is_none(saved):
    assert EarningsTracker(saved).summary() == EarningsSummary(
        NONE, None, 0.0, 0, 0, None, 0, (), (), ())


# -- the missions --------------------------------------------------------------

def test_missions_count_once_and_from_the_start_of_the_session(tracker):
    first = Mission("a", "Haul", T0)
    assert tracker.add_missions([Mission("old", "Before", T0 - 1), first])
    assert not tracker.add_missions([first])
    assert tracker.summary().missions == 1


def test_a_mission_from_before_the_stop_counts_however_late_it_is_read(tracker):
    tracker.stop(T0 + 8)
    before, after = Mission("a", "Before", T0 + 8), Mission("b", "After", T0 + 8.1)
    assert tracker.add_missions([before, after])
    assert not tracker.add_missions([before, after])
    assert titles(tracker.summary().payouts) == [(("Before",), None)]


def test_missions_finished_while_they_were_not_tracked_stay_out(tracker):
    """What the log has of them is read again once they are."""
    done = [Mission(name, name, T0 + at)
            for name, at in (("Before", 100), ("Off", 200), ("On", 300))]
    tracker.add_missions(done[:1])
    assert tracker.track_missions(False, T0 + 150)
    assert not tracker.add_missions(done)
    assert tracker.track_missions(True, T0 + 250)
    assert not tracker.track_missions(True, T0 + 400)       # it was on already
    after_a_crash = EarningsTracker(json.loads(json.dumps(tracker.dump())))
    after_a_crash.track_missions(True, T0 + 500)
    for one in (tracker, after_a_crash):
        assert one.add_missions(done)
        assert [payout.titles[0] for payout in one.summary().payouts] == ["On", "Before"]


def test_a_session_that_starts_with_them_off_counts_from_the_tick():
    tracker = EarningsTracker()
    tracker.track_missions(False, T0)
    tracker.start(T0)
    assert not tracker.add_missions([Mission("a", "Off", T0 + 1)])
    tracker.track_missions(True, T0 + 2)
    assert tracker.add_missions([Mission("a", "Off", T0 + 1), Mission("b", "On", T0 + 2)])
    assert tracker.summary().missions == 1


def titles(found):
    return [(payout.titles, payout.pay) for payout in found]


def test_a_payout_goes_to_the_mission_it_came_with():
    missions = [Mission("a", "One", 100.0), Mission("b", "Two", 200.0),
                Mission("c", "Three", 300.0)]
    moves = [Move(10, 100.2), Move(-7, 100.3), Move(20, 198.5), Move(99, 250.0)]
    assert titles(payouts(missions, moves)) == [
        (("One",), 10), (("Two",), 20), (("Three",), None)]


def test_missions_handed_in_together_get_their_own_pay_while_the_numbers_match():
    missions = [Mission("b", "Two", 102.0), Mission("a", "One", 100.0)]
    assert titles(payouts(missions, [Move(10, 100.1), Move(20, 102.1)])) == [
        (("One",), 10), (("Two",), 20)]
    assert titles(payouts(missions, [Move(30, 102.1)])) == [(("One", "Two"), 30)]
    assert titles(payouts(missions, [])) == [(("One", "Two"), None)]
    apart = [Mission("a", "One", 100.0), Mission("b", "Two", 115.0)]
    assert titles(payouts(apart, [Move(30, 115.1)])) == [(("One", "Two"), 30)]


@pytest.mark.parametrize("away, paid", [(-3.5, False), (-3, True), (15, True), (15.5, False)])
def test_how_long_before_or_after_its_mission_a_payout_may_come(away, paid):
    (one,) = payouts([Mission("a", "One", 100.0)], [Move(1, 100.0 + away)])
    assert (one.pay == 1) is paid


def test_what_is_sold_right_after_a_mission_is_not_its_pay():
    missions = [Mission("a", "One", 100.0)]
    sold = [Move(5_000, 108.0), Move(700, 98.0)]
    assert titles(payouts(missions, [*sold, Move(10, 100.1)])) == [(("One",), 10)]
    both = [*missions, Mission("b", "Two", 104.0)]
    assert titles(payouts(both, [*sold, Move(20, 104.2), Move(10, 100.1)])) == [
        (("One",), 10), (("Two",), 20)]


def sure(missions, moves):
    return [(payout.pay, payout.sure) for payout in payouts(missions, moves)]


def test_more_money_than_missions_makes_the_pay_an_estimate():
    """A four-way share of 120,000, and a friend's 10,000: the time alone cannot
    say which was which."""
    contract = [Mission("a", "Shared", 100.0)]
    assert sure(contract, []) == [(None, True)]
    assert sure(contract, [Move(30_000, 101.0)]) == [(30_000, True)]
    assert sure(contract, [Move(10_000, 100.2), Move(30_000, 101.0)]) == [(10_000, False)]
    assert sure(contract, [Move(-10_000, 100.2), Move(30_000, 101.0)]) == [(30_000, True)]
    both = [*contract, Mission("b", "Shared too", 102.0)]
    shares = [Move(30_000, 100.3), Move(12_500, 102.4)]
    assert sure(both, shares) == [(30_000, True), (12_500, True)]
    assert sure(both, [*shares, Move(5_000, 104.0)]) == [(30_000, False), (12_500, False)]


def test_a_share_that_comes_late_is_nobodys_but_is_earned(tracker):
    tracker.add_missions([Mission("a", "Shared", T0 + 1)])
    tracker.see(seen(31_000), T0 + 1 + 20)
    assert (("Shared",), None) in titles(tracker.summary().payouts)
    assert figures(tracker) == (30_000, 0, 30_000)


def test_a_leader_who_hands_out_the_shares_kept_the_rest(tracker):
    tracker.add_missions([Mission("a", "Shared", T0 + 1)])
    tracker.see(seen(121_000), T0 + 2)
    for sent in (1, 2, 3):
        tracker.see(seen(121_000 - 30_000 * sent), T0 + 2 + sent)
    play(tracker, T0 + 6, 3_594, 31_000)
    summary = tracker.summary()
    assert figures(tracker) == (120_000, 90_000, 30_000)
    assert (summary.payouts[0].pay, summary.payouts[0].sure) == (120_000, True)
    assert (summary.per_hour, summary.net_per_hour) == (120_000, 30_000)


def test_a_batch_was_accepted_when_the_first_of_it_was():
    missions = [Mission("a", "One", 100.0, 50.0), Mission("b", "Two", 102.0, 20.0),
                Mission("c", "Three", 103.0)]
    pay = Move(30, 102.1)
    (batch,) = payouts(missions, [pay])
    assert (batch.taken, batch.at, batch.paid) == (20.0, 103.0, (pay,))


def test_a_payout_between_two_missions_goes_to_the_nearer():
    late = 100.0 + PAID_AFTER_S + 1
    missions = [Mission("a", "One", 100.0), Mission("b", "Two", late)]
    assert titles(payouts(missions, [Move(5, late - 2)])) == [(("One",), None), (("Two",), 5)]


# -- everything that came in ---------------------------------------------------

def lines(found):
    return [(line.kind, line.titles, line.pay) for line in found]


def test_each_rise_of_the_wallet_is_a_line_and_a_fall_is_none():
    moves = [Move(10, 100.2), Move(-7, 100.3), Move(40, 151.0), Move(60, 160.5), Move(99, 250.0)]
    sales = [Trade(ITEM, 40, 150.0, "item_Name_Ale"), Trade(CARGO, 60, 158.0)]
    found = income([Mission("a", "One", 100.0), Mission("b", "Two", 300.0)], moves, sales)
    assert lines(found) == [
        (MISSION, ("One",), 10), (ITEM, ("item_Name_Ale",), 40), (CARGO, (), 60),
        (OTHER, (), 99), (MISSION, ("Two",), None)]
    assert [line.at for line in found] == [100.0, 151.0, 160.5, 250.0, 300.0]
    assert all(line.sure for line in found)
    assert [line.paid for line in found[1:]] == [(moves[2],), (moves[3],), (moves[4],), ()]


def test_the_price_tells_a_sale_from_a_missions_pay_and_from_another_sale():
    missions = [Mission("a", "One", 100.0)]
    sales = [Trade(ITEM, 40, 99.0, "x"), Trade(ITEM, 70, 99.5, "y")]
    # Both came nearer to the mission's end than its own pay.
    moves = [Move(70, 100.1), Move(40, 100.2), Move(500, 101.0)]
    assert lines(income(missions, moves, sales)) == [
        (MISSION, ("One",), 500), (ITEM, ("y",), 70), (ITEM, ("x",), 40)]


def test_at_another_price_it_is_the_sale_just_before_unless_a_mission_paid():
    mission, sale = Mission("a", "One", 101.0), Trade(ITEM, 40, 100.0, "x")
    assert lines(income([], [Move(39, 101.0)], [sale])) == [(ITEM, ("x",), 39)]
    assert lines(income([mission], [Move(39, 101.0)], [sale])) == [(MISSION, ("One",), 39)]
    # And the mission's pay does not use the sale up.
    assert lines(income([mission], [Move(500, 101.0), Move(39, 102.0)], [sale])) == [
        (MISSION, ("One",), 500), (ITEM, ("x",), 39)]


@pytest.mark.parametrize("price", [40, 41])
@pytest.mark.parametrize("after, kind", [
    (-0.1, OTHER), (0, ITEM), (15, ITEM), (15.1, OTHER)])
def test_how_long_after_a_sale_its_money_may_come(after, kind, price):
    sale = Trade(ITEM, price, 100, "x")
    assert [line.kind for line in income([], [Move(40, 100 + after)], [sale])] == [kind]


def test_a_sale_is_paid_once_and_of_many_alike_the_first_is_first():
    # A pile sold faster than the money comes: none of it is left without a name.
    sales = [Trade(ITEM, 40, 100.0 + number, f"x{number}") for number in range(20)]
    moves = [Move(40, 103.5 + number) for number in range(20)]
    assert lines(income([], moves, sales)) == [(ITEM, (sale.item,), 40) for sale in sales]
    assert lines(income([], moves[:2], sales[:1])) == [(ITEM, ("x0",), 40), (OTHER, (), 40)]


def test_at_another_price_it_is_not_one_the_shop_refused_before():
    sales = [Trade(ITEM, 70, 100.0, "refused"), Trade(ITEM, 40, 105.0, "sold")]
    assert lines(income([], [Move(39, 106.0)], sales)) == [(ITEM, ("sold",), 39)]


def test_each_fall_of_the_wallet_is_a_line_of_the_spending():
    moves = [Move(-40, 100.5), Move(-66, 110.0), Move(9, 120.0), Move(-25, 199.3), Move(-7, 300.0)]
    trades = [Trade(ITEM, -40, 100.0, "x"), Trade(CARGO, -57, 109.0), Trade(CLAIM, 0, 200.0),
              Trade(ITEM, 7, 299.0, "sold")]
    found = spending(moves, trades)
    # The cargo with the fee for loading it, and nothing for what was sold.
    assert lines(found) == [
        (ITEM, ("x",), -40), (CARGO, (), -66), (CLAIM, (), -25), (OTHER, (), -7)]
    assert [line.paid for line in found] == [(move,) for move in moves if move.amount < 0]


def test_a_price_tells_a_purchase_from_a_claim_beside_it():
    trades = [Trade(CLAIM, 0, 101.0), Trade(ITEM, -40, 100.0, "x")]
    assert lines(spending([Move(-900, 100.4), Move(-40, 101.0)], trades)) == [
        (CLAIM, (), -900), (ITEM, ("x",), -40)]


@pytest.mark.parametrize("away, kind", [
    (-5.1, OTHER), (-5, CLAIM), (5, CLAIM), (5.1, OTHER)])
def test_how_far_from_a_claim_its_money_may_go(away, kind):
    assert [line.kind for line in spending([Move(-9, 100 + away)], [Trade(CLAIM, 0, 100)])] \
        == [kind]


def test_sales_count_once_and_from_the_start_of_the_session(tracker):
    first = Trade(ITEM, 40, T0, "x")
    assert tracker.add_trades([Trade(ITEM, 9, T0 - 1, "old"), first])
    # The same one again, read once the game's list of items was there.
    assert not tracker.add_trades([first, Trade(ITEM, 40, T0, "item_Name_X")])
    tracker.see(seen(1_040), T0 + 1)
    assert titles(tracker.summary().payouts) == [(("x",), 40)]
    tracker.stop(T0 + 2)
    late = [Trade(ITEM, 1, T0 + 2, "read late"), Trade(ITEM, 1, T0 + 2.1, "after")]
    assert tracker.add_trades(late) and not tracker.add_trades(late)
    assert [trade.item for trade in tracker._session.trades] == ["x", "read late"]


def test_a_sale_the_shop_refused_names_no_money(tracker):
    asked = Trade(CARGO, 40, T0 + 1)
    assert tracker.add_trades([asked])
    assert tracker.add_trades([dataclasses.replace(asked, refused=True)])
    # Read again from the top of the log, both at once.
    assert not tracker.add_trades([asked, dataclasses.replace(asked, refused=True)])
    tracker.see(seen(1_500), T0 + 2)
    assert lines(tracker.summary().payouts) == [(OTHER, (), 500)]


def test_without_the_missions_their_pay_is_income_like_any_other(tracker):
    tracker.add_missions([Mission("a", "Haul", T0 + 1), Mission("b", "Unpaid", T0 + 900)])
    tracker.see(seen(1_500), T0 + 1)
    assert lines(tracker.summary(missions=False).payouts) == [(OTHER, (), 500)]
    assert tracker.summary().missions == 2


# -- Game.log ------------------------------------------------------------------

ID = "77d33f80-2ee3-4c87-9cc5-86cce81fb5d0"


def note(text, mission=ID, at="03:36:04.053"):
    return (f"<2026-05-03T{at}Z> [Notice] <SHUDEvent_OnNotification> Added notification "
            f'"{text}: " [57] to queue. New queue size: 1, MissionId: [{mission}], '
            "ObjectiveId: [] [Team_CoreGameplayFeatures][Missions][Comms]\n")


def end(how="Complete", mission=ID, at="03:42:03.672"):
    return (f"<2026-05-03T{at}Z> [Notice] <EndMission> Ending mission for player. "
            f"MissionId[{mission}] Player[Pilot] PlayerId[846283303127] CompletionType[{how}] "
            "Reason[Mission Ended] [Team_MissionFeatures][Missions]\n")


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "Game.log"
    path.write_text("", encoding="utf-8")

    def write(*lines):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("".join(lines))
    write.path = path
    return write


def sold(name, price, at="03:42:05.300"):
    return (f"<2026-05-03T{at}Z> [Notice] <CEntityComponentShopUIProvider::SendShopSellRequest> "
            "Sending SShopSellRequest - playerId[846283303127] shopId[458] "
            f"shopName[SCShop_Levski_Refinery_Store] kioskId[459] client_price[{price}] "
            f"itemClassGUID[{ID}] itemName[{name}] quantity[1]  [Team_NAPU][Shops][UI]\n")


CARGO_SOLD = (
    "<2026-05-03T03:42:09.500Z> [Notice] "
    "<CEntityComponentCommodityUIProvider::SendCommoditySellRequest> Sending "
    "SShopCommoditySellRequest - playerId[846283303127] shopId[458] shopName[TDD_SCShop-001] "
    f"kioskId[459] amount[4082.000000] resourceGUID[{ID}] autoLoading[1] quantity[1] "
    "transactionMode[ResourceContainer] Cargo Box Data:  [boxSize[1] | unitAmount[1]] "
    "[Team_NAPU][Shops][UI]\n")


def bought(name, price):
    return sold(name, price).replace("Sell", "Buy")


def off_the_shelf(name, price):
    return bought(name, price).replace(
        "ShopUIProvider::SendShop", "ShoppingProvider::SendStandardItem")


CARGO_BOUGHT = CARGO_SOLD.replace("Sell", "Buy").replace(
    " amount[4082.000000]", " price[57582.000000] shopPricePerCentiSCU[1.999375]")
CLAIMED = ("<2026-05-03T03:42:11.250Z> [Notice] <RmTokenResponseClaim> Received claim response "
           f"[{ID}] from server, result: Success [Team_GameServices][Insurance][ASOP]\n")


def answer(result, what="Selling", at="03:42:06.100"):
    return (f"<2026-05-03T{at}Z> [Notice] <CEntityComponentShopUIProvider::RmShopFlowResponse> "
            "Received ShopFlowResponse - playerId[846283303127] shopId[458] kioskId[459] "
            f"kioskState[SellRequestProcessing] result[{result}] type[{what}] [Shops][UI]\n")


CARGO_REFUSED = (
    "<2026-05-03T03:42:10.700Z> [Error] "
    "<CEntityComponentCommodityUIProvider::RmToken_CommodityTransactionResponse> Commodity "
    "Transaction Response Error - playerId[846283303127] result[CargoRemovalFailed] "
    "type[Selling] [Team_CoreGameplayFeatures][Shops]\n")


def test_the_log_says_what_the_shop_refused(log):
    log(sold("Old", "1", at="03:41:00.000"),                # never answered
        bought("Knife", "9"), sold("Ale", "7"), sold("Cut", "8", at="03:42:05.900"), CARGO_SOLD)
    tail = MissionLogTail(log.path)
    *_, knife, ale, cut, cargo = tail.poll()
    log(answer("InvalidItem", "Buying"), answer("InventoryItemFail"), CARGO_REFUSED,
        answer("Success"), answer("InventoryItemFail"))
    assert tail.poll() == [dataclasses.replace(one, refused=True) for one in (knife, ale, cargo)]
    assert (knife.price, cut.item) == (-9, "Cut")


def test_a_shelf_answers_for_itself_and_a_rental_for_nothing_bought(log):
    log(bought("Knife", "9"), off_the_shelf("Water", "3"), answer("InvalidItem", "Renting"),
        answer("TimedOut", "").replace("ShopUIProvider", "ShoppingProvider"))
    knife, water, refused = MissionLogTail(log.path).poll()
    assert (knife.item, refused) == ("Knife", dataclasses.replace(water, refused=True))


def test_what_is_sold_bought_and_claimed_comes_with_its_price(log):
    log(sold("Mining_Focus_MK2", "1088.600000"), CARGO_SOLD, off_the_shelf("Ale", "7.000000"),
        CARGO_BOUGHT, CLAIMED, CLAIMED.replace("Success", "Failure"), sold("Cut", "x"),
        note("Contract Accepted:  Haul"), end(), note("Contract Complete: Haul"))
    *trades, mission = MissionLogTail(log.path).poll()
    assert trades == [
        Trade(ITEM, 1089, 1777779725.3, "Mining_Focus_MK2"), Trade(CARGO, 4082, 1777779729.5),
        Trade(ITEM, -7, 1777779725.3, "Ale"), Trade(CARGO, -57582, 1777779729.5),
        Trade(CLAIM, 0, 1777779731.25)]
    assert mission.title == "Haul"


def test_a_finished_mission_comes_with_its_name_and_time(log):
    tail = MissionLogTail(log.path)
    log(note("Entering Armistice Zone", mission=""),
        note("Contract Available: Ambush XenoThreat Strike Wing", at="03:30:00.000"),
        note("Contract Accepted:  Ambush XenoThreat Strike Wing"),
        note("New Objective: Go to the Wing", at="03:36:05.000"))
    assert tail.poll() == []
    log(end(), note("Contract Complete: Ambush XenoThreat Strike Wing", at="03:42:03.675"))
    assert tail.poll() == [
        Mission(ID, "Ambush XenoThreat Strike Wing", 1777779723.672, 1777779364.053)]
    assert tail.poll() == []


@pytest.mark.parametrize("how", ["Fail", "Abandon"])
def test_a_mission_that_was_not_finished_does_not_count(log, how):
    log(note("Contract Accepted:  Haul"), end(how), note("Contract Failed: Haul"))
    tail = MissionLogTail(log.path)
    assert tail.poll() == [] and tail.poll() == []


def test_the_name_may_come_with_the_next_look(log):
    tail = MissionLogTail(log.path)
    log(note("Contract Accepted:  Haul"), end())
    assert tail.poll() == []
    log(note("Contract Complete: Haul"))
    assert [mission.title for mission in tail.poll()] == ["Haul"]


@pytest.mark.parametrize("took, name", [
    ("Contract Accepted:  Haul", "Haul"), ("合同已接受：运送货物", "运送货物"), ("Haul", "Haul")])
def test_a_mission_with_no_note_at_its_end_still_counts(log, took, name):
    log(note(took), end(), end(mission="b" + ID[1:]))
    tail = MissionLogTail(log.path)
    assert tail.poll() == []
    assert [(mission.title, mission.taken) for mission in tail.poll()] == [
        (name, 1777779364.053), ("", None)]


@pytest.mark.parametrize("took, done, name", [
    # Two spaces after the one, and a colon in the name.
    ("Contract Accepted:  Verified Bounty: Jonah Baert", "Contract Complete: Verified Bounty: "
     "Jonah Baert", "Verified Bounty: Jonah Baert"),
    # Star Citizen 5.0's note as it ends is the name alone.
    ("Contract Accepted:  Bounty: Jonah Baert", "Bounty: Jonah Baert", "Bounty: Jonah Baert"),
    # Words that end in no colon.
    ("Contract accepted Haul", "Contract complete Haul", "Haul"),
    # What the words before it end in is the same in some languages.
    ("Contrat accepté : Livraison", "Contrat terminé : Livraison", "Livraison"),
    ("合同已接受：运送货物", "合同已完成：运送货物", "运送货物"),
    # The tags Smart Citizen puts on a title are none of its name.
    ("Contract Accepted:  Defend <EM4>[BP]</EM4> <EM4>[100 XP]</EM4>",
     "Contract Complete: Defend <EM4>[BP]</EM4> <EM4>[100 XP]</EM4>", "Defend"),
    # Nothing in common: another note under its id.
    ("Contract Accepted:  Haul", "Objective Withdrawn: Go", ""),
])
def test_the_name_is_what_both_notes_end_in(took, done, name):
    assert mission_name(took, done) == name
