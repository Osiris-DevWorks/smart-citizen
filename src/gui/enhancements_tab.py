"""Enhancements tab for Smart Citizen.

One page since 4.0.1: on top a bar that says how the enhancements stand, with
one button for the next step there is. Under it every enhancement with its
switch, and then the missions' settings, their titles, the Tag Builder and the
favorites, each in a section that folds away. Closed, its line shows what is
set, as the game will (``src/utils/enhancement_preview.py``). A dot marks what
waits for the next generation, beside the setting and on its section's line.
"""
import logging
import re

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPalette
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from src.gui.enhancements_widgets import (
    GAP, ICONS, INSET, STATS, Beside, Caution, CrateLine, Dot, GameLine, JoinedButtons, Meter,
    Rows, Section, ShortenedLabel, TitledBox, WideButton, Words, WrappingCheckBox, lay_out_now,
    renew_sizes,
)
from src.gui.tab_pieces import (
    BUSY, BUTTON_GAP, GOOD, IDLE, WAITING, RowPicker, StatusCard, path_pixmap, style_card_button,
    style_field, wrapped_tip,
)
from src.gui.tag_mapping_dialog import TagMappingDialog
from src.gui.theme import get_title_color, host_in_scroll_area, needs_apply_style
from src.utils.enhancement_preview import (
    FAVORITES, HAUL_REP, HAUL_TRACK, crate_label, dim, haul_title, starred_ship,
    stock_haul_title, tag_of, tagged_name,
)
from src.utils.i18n import tr
from src.utils.settings import AppSettings
from src.utils.tag_builder import (
    CATEGORIES, ELEMENT_LABELS, LOCATION_DETAILS,
    MAPPED_KIND_NAMES, MISSION_TITLE_PLACEMENTS, PLACEMENTS, RANK_SEPARATORS,
    REMOVE_WORD_OPTIONS, ROUTE_ARROWS, SEPARATORS, SHORTEN_PHRASE_OPTIONS,
    SIZE_ABBREV_BY_WORD, STYLES_BY_KIND, TITLE_SEPARATORS, USAGE_MAX_CODES_CHOICES, TagConfig,
    default_config, enclosings_for,
)
from src.utils.user_ini_manager import write_user_ini_text

# All cargo-size words, for the single "Shorten cargo sizes" master toggle.
_ALL_SIZE_WORDS: frozenset[str] = frozenset(SIZE_ABBREV_BY_WORD)
# What the single "Shorten original titles" toggle shortens.
_SHORTEN_PHRASES: frozenset[str] = frozenset(key for key, *_ in SHORTEN_PHRASE_OPTIONS)

logger = logging.getLogger(__name__)

MISSION_TITLES = "mission_titles"
_CATEGORY_LABELS: dict[str, str] = {
    "components":   "Components",
    "missiles":     "Missiles",
    "ship_weapons": "Ship Weapons",
    "commodities":  "Commodities",
    MISSION_TITLES: "Mission Titles",
    "armor":        "Armor",
}
# The kinds the Tag Builder has a page for, and the enhancement that writes each
# one's tag on its items.
KINDS = tuple(kind for kind in CATEGORIES if kind != MISSION_TITLES)
WRITTEN_WITH = {"components": "ship_items", "missiles": "ship_items",
                "ship_weapons": "ship_items", "commodities": "commodities", "armor": "gear"}

# The mission detail fields (#121), in two columns.
# #331: "Resource Signatures:" is the breakdown block in the DETAILS body for
# Recco Battaglia scan/mining contracts -- one line per targeted ore with its
# full RS value progression. Independent of the "Show Resource Signatures (RS)
# next to ore names" checkbox (which annotates the ore's own display name
# instead of adding a body line).
# "ace" controls ONLY the "Ace Pilot: Yes" body line: the [BP]/[ACE]/rep-xp
# mission-TITLE markers are the General Tags (2.2.0), see
# AppSettings.get_mission_title_tags().
MISSION_FIELDS = (
    ("mission_type",  "enhancements.mission_field_mission_type"),
    ("difficulty",    "enhancements.mission_field_difficulty"),
    ("spawns",        "enhancements.mission_field_hostiles"),
    ("reputation",    "enhancements.mission_field_reputation"),
    ("blueprints",    "enhancements.mission_field_blueprints"),
    ("ace",           "enhancements.mission_field_ace_pilot"),
    ("cooldown",      "enhancements.mission_field_cooldown"),
    ("resource_signatures", "enhancements.mission_field_resource_signatures"),
)
# The tags on a mission's title. [BP Complete] sits next to [BP], as it does in
# the title. "rs" is in a box of its own: it is one mission family's (Recco
# Battaglia's Scan/Mining contracts), not every mission's.
GENERAL_TAGS = (
    ("rep",       "enhancements.mt_tag_rep_cb"),
    ("blueprint", "enhancements.mt_tag_blueprint_cb"),
    (AppSettings.MISSION_TITLE_TAG_BP_COMPLETE, "enhancements.mt_tag_bp_complete_cb"),
    ("ace",       "enhancements.mt_tag_ace_cb"),
    ("rep_track", "enhancements.mt_tag_rep_track_cb"),
)
SCANNING_TAG = ("rs", "enhancements.mt_tag_rs_cb")
# Mission Labels: the section headers, by their key in settings.
MISSION_LABELS = (
    ("details", "enhancements.mission_label_details"),
    ("blueprints", "enhancements.mission_label_blueprints"),
    ("items", "enhancements.mission_label_item_rewards"),
    ("blueprint_data", "enhancements.mission_label_blueprint_data"),
)

# How the DataForge cache stands.
FORGE_MISSING, FORGE_OUTDATED, FORGE_FRESH = "not_extracted", "outdated", "up_to_date"

# -- the shape of the page --
# Between its parts and under the last one, and between the halves of a box.
PART_GAP, PAGE_BOTTOM, HALF_GAP = 12, 10, 40
# The most room a line over some settings asks for, and the width of a
# mission label's box and of a button at the end of a section.
NOTE_WIDTH, FIELD_WIDTH, BUTTON_WIDTH = 220, 320, 140
# On a kind of tag's page: the style of an element, its button, what is picked
# beside them, and how far that is away.
STYLE_WIDTH, MAPPING_WIDTH, PICKER_WIDTH, TAG_GAP = 180, 120, 200, 60


def _bold(widget: QWidget) -> None:
    # Through the font, not a style sheet, so that its width is known at once.
    font = widget.font()
    font.setBold(True)
    widget.setFont(font)


def _side_by_side(*parts: QWidget, gap: int = GAP) -> QWidget:
    """Widgets from the left, each as wide as it likes, as one thing to lay
    out."""
    holder = QWidget()
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(gap)
    for part in parts:
        line.addWidget(part, 0, Qt.AlignmentFlag.AlignVCenter)
    line.addStretch()
    return holder


def _clear(area: QScrollArea) -> QScrollArea:
    """A scroll area without a frame or a background of its own."""
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidgetResizable(True)
    area.viewport().setAutoFillBackground(False)
    area.widget().setAutoFillBackground(False)
    return area


def _same_width(*widgets: QWidget, least: int = 0) -> None:
    """As wide as the widest of them, so that they stand in a column."""
    for widget in widgets:
        widget.setMinimumWidth(0)
    widest = max((widget.sizeHint().width() for widget in widgets), default=0)
    for widget in widgets:
        widget.setMinimumWidth(max(widest, least))


def _element_widths() -> "tuple[int, int]":
    """What the longest name and the longest style of an element take, whatever
    kind of tag it is part of, so that they stand in one place on every page."""
    name, style, names = WrappingCheckBox(marks=False), RowPicker(), []
    for label in ELEMENT_LABELS.values():
        name.setText(label)
        names.append(name.sizeHint().width())
    for styles in STYLES_BY_KIND.values():
        style.addItems([label for _key, label in styles])
    return max(names), max(style.sizeHint().width(), STYLE_WIDTH)


def _parted(text: str) -> "tuple[str, str]":
    """A tick box's text as its name and what stands in the brackets that end
    it, if any: ``Rep Tag`` and ``(adds "[500 REP]")``."""
    found = re.fullmatch(r"(.*?)\s*([(（].*[)）])", text, re.DOTALL)
    return found.groups() if found else (text, "")


def _aside(key: str) -> str:
    """What stands in the brackets that end a preview's text: ``(route off)``."""
    found = re.search(r"[(（][^()（）]*[)）]\s*$", tr(key))
    return found[0].strip() if found else ""


class _Texts:
    """A widget that knows the text of each of its parts by its key, so that a
    language switch sets them all again."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._texts: list = []

    def _put(self, setter, key: str) -> None:
        """Set a text now, and again after a language switch."""
        self._texts.append((setter, key))
        setter(tr(key))

    def _put_tip(self, key: str, *widgets: QWidget) -> None:
        for widget in widgets:
            self._put(lambda text, w=widget: w.setToolTip(wrapped_tip(text)), key)

    def _label(self, key: str, inset: int = 0) -> QLabel:
        label = QLabel()
        label.setIndent(inset)
        self._put(label.setText, key)
        return label

    def _preview_line(self, inset: int = 0) -> "tuple[QLabel, GameLine]":
        """The label of a preview and its line, which both say on hover what
        is bright in it and what is dimmed."""
        label, line = self._label("enhancements.preview_label", inset), GameLine()
        self._put_tip("enhancements.preview_hint", label, line)
        return label, line

    def _box(self, title: str, note: str, *parts) -> TitledBox:
        """A titled box: a line about what is in it, if there is one, and then
        *parts*, widgets and layouts, one under the other."""
        box = TitledBox()
        self._put(box.setTitle, title)
        rows = QVBoxLayout(box)
        rows.setContentsMargins(12, 8, 12, 10)
        rows.setSpacing(2)
        if note:
            line = Words(NOTE_WIDTH)
            line.setMinimumHeight(26)
            self._put(line.setText, note)
            rows.addWidget(line)
        for inside in parts:
            if isinstance(inside, QWidget):
                rows.addWidget(inside)
            else:
                rows.addLayout(inside)
        rows.addStretch()
        return box

    def _reset_button(self, tip: str, reset) -> QPushButton:
        button = WideButton(BUTTON_WIDTH)
        self._put(button.setText, "enhancements.reset_defaults_btn")
        self._put_tip(tip, button)
        button.clicked.connect(reset)
        return button

    def retranslate_ui(self) -> None:
        for setter, key in self._texts:
            setter(tr(key))


class _Page(QWidget):
    """The whole page, which shares out the height it gets: its wrapped texts
    are its own business. Passed on, they made the scroll area around it ask
    for all the height the page would like, and scroll."""

    def hasHeightForWidth(self):  # noqa: N802 (Qt's name)
        return False


class EnhancementsTab(_Texts, QWidget):
    """Tab for optional enhancements: localization enhancements and ship favorites."""

    merge_requested = pyqtSignal()
    enhancements_pipeline_requested = pyqtSignal()   # extract DataForge if needed, then generate
    # The bar's Apply Enhancements, which is the toolbar's.
    apply_requested = pyqtSignal()
    # (old_prefix, new_prefix) — the favourite sort prefix changed. MainWindow
    # re-prefixes in-memory favourites to match the migrated user.ini before
    # reloading, so the reload's pending-edit snapshot doesn't clobber the new
    # prefix back to the old one (#140).
    favorite_prefix_changed = pyqtSignal(str, str)
    # A category tick changed: True while the ticks on screen differ from
    # the saved set (#532). MainWindow keeps Apply Enhancements red for a
    # pending tick, since Apply saves it first.
    category_ticks_changed = pyqtSignal(bool)
    # The General Tags "BP Completed" switch changed (saved already).
    # MainWindow re-weaves the [BP Complete] title tag, as for an Owned change.
    bp_complete_tag_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._loaded_prefix = AppSettings.get_favorite_prefix()
        # Two of the reasons to generate, see _needs_generating: the set on
        # disk is not current or something outside this tab changed, and the
        # tags are not those the set was generated with.
        self._enhancements_dirty = False
        # The categories a saved tick turned on since the last run, whose files
        # may be missing or set aside from an older one: while the set is due
        # for them alone, the card names those still ticked and no other
        # (_set_due).
        self._restored_categories: set = set()
        self._tag_dirty = False
        self._prefix_dirty = False
        # What the set was generated with, which names what changed since. A set
        # from before 4.0.1 does not say: then what was saved when the tab
        # first looked at it.
        self._generated_with: dict = {}
        # Whether an apply is due, None while MainWindow is still finding out.
        self._apply_due = None
        # The bar's button is locked while an extraction or a generation runs
        # (#483), see set_changes_locked.
        self._changes_locked = False
        self._changes_lock_reason = ""
        self._operation_message = self._operation_title = self._progress_text = ""
        self._forge_state = ""
        # (setter, getter) of every setting shown as it is saved (_keep).
        self._settings_shown: list = []
        # While they are set from the settings, which is no change of the user's.
        self._reloading = False
        # What shows that a setting waits: (its section, if it is in one, its
        # keys in settings, the setter).
        self._marks: list = []
        # The section the tour opened, which closes as it goes on to another.
        self._shown_by_the_tour = None
        self.setup_ui()

    def setup_ui(self):
        self._page = _Page()
        page = QVBoxLayout(self._page)
        page.setContentsMargins(16, 12, 16, 0)
        page.setSpacing(PART_GAP)
        # Around it all for a window smaller than the bar and a little of the
        # rest, as around every other tab. Each frame is in its place before it
        # is filled: Qt styles all that is in one again when it gets a parent.
        content = QWidget()
        hosted = QVBoxLayout(content)
        hosted.setContentsMargins(0, 0, 0, 0)
        hosted.addWidget(self._page)
        host_in_scroll_area(self, content)
        page.addWidget(self._build_bar())
        # The rest scrolls by itself, so that the bar stays in view.
        self._settings = QWidget()
        self._area = QScrollArea()
        self._area.setWidget(self._settings)
        page.addWidget(_clear(self._area), 1)
        parts = QVBoxLayout(self._settings)
        parts.setContentsMargins(0, 0, 0, PAGE_BOTTOM)
        parts.setSpacing(PART_GAP)
        self._tag_builder_pages: dict = {}
        # The categories fold as the sections do, but start open.
        categories = self._build_enhancements_group()
        self._sections = (self._build_missions_section(), self._build_titles_section(),
                          self._build_tag_builder_section(), self._build_favorites_section())
        for section in (categories, *self._sections):
            section.opened.connect(lambda s=section: self._bring_into_view(s))
            parts.addWidget(section)
        # All the room that is left over, or the boxes would take some of it.
        parts.addStretch(1)

        self._generated_with = self._read_generated_with()
        self._forge_state = self._read_forge_state()
        # Start with something to do when there's nothing generated yet or the
        # DataForge cache is stale.
        self._set_enhancements_dirty(self._compute_initial_enhancements_dirty())
        # #363: derive the starting state rather than asserting clean. This
        # was an unconditional "clean", which made launch the one moment the
        # freshness check never ran — it was wired only to the channel switch —
        # so INIs that didn't match the tag config were invisible on startup.
        # See the module docstring of tests/test_tag_config_staleness_startup.py
        # for the reported symptom and why cycling the checkbox appeared to fix it.
        self.refresh_tag_builder_dirty_state()
        self.refresh_styles()

    def _keep(self, setter, saved) -> None:
        """Show a setting as it is saved, now and again after Import Settings."""
        self._settings_shown.append((setter, saved))
        setter(saved())

    def _mark(self, section: "Section | None", keys, show) -> None:
        """Have *show* say whether one of the settings *keys* waits for the
        next generation, and the line of the *section* it is in with it."""
        self._marks.append((section, frozenset(keys), show))

    # ── The shape of the page ────────────────────────────────────────────────

    def show_section(self, part: QWidget) -> None:
        """Open the section *part* is in and bring *part* into view, for the
        tour. The one it opened before closes again."""
        section = next(one for one in (self._enhancements_group, *self._sections)
                       if one is part or one.isAncestorOf(part))
        before = self._shown_by_the_tour
        if before not in (None, section):
            before.set_open(False)
        if not section.is_open():
            self._shown_by_the_tour = section
            section.set_open(True)
        self._bring_into_view(part)

    def _bring_into_view(self, part: QWidget) -> None:
        """Scroll to all of *part*, or to its top where it has no room."""
        lay_out_now()
        bar, room = self._area.verticalScrollBar(), self._area.viewport().height()
        top = part.mapTo(self._settings, part.rect().topLeft()).y()
        bottom = top + part.height()
        if bottom > bar.value() + room:
            bar.setValue(min(top, bottom - room))
        elif top < bar.value():
            bar.setValue(top)

    def refresh_styles(self) -> None:
        """Re-apply the theme's colors (MainWindow calls this after a live
        theme swap, with its toolbar buttons)."""
        for kind in (Dot, JoinedButtons, Section, Words):
            for widget in self.findChildren(kind):
                widget.refresh_styles()
        for field in (*self._header_inputs.values(), self._rep_xp_label_input):
            style_field(field)
        self._star.setPixmap(path_pixmap(ICONS[FAVORITES](), get_title_color()))
        self._sync_switches()
        self._show_bar()

    # ── The bar ──────────────────────────────────────────────────────────────

    def _build_bar(self) -> StatusCard:
        self._bar = StatusCard()
        self._bar.setMinimumHeight(64)
        self._bar_title = QLabel()
        self._bar_title.setStyleSheet("font-weight: bold; font-size: 15px;")
        self._bar.words.addWidget(self._bar_title)
        self._bar_line = ShortenedLabel()
        self._bar_line.setProperty("role", "secondary")
        self._bar_line.setObjectName("barLine")
        self._bar_line.setStyleSheet("QLabel#barLine { font-size: 12px; }")
        self._bar.words.addWidget(self._bar_line)
        self._meter = Meter()
        # Between the words and the buttons, with more of the room than them.
        self._bar.layout().insertWidget(2, self._meter, 3)

        self._apply_when_done = WrappingCheckBox(marks=False)
        self._put(self._apply_when_done.setText, "enhancements.apply_when_done")
        self._keep(self._apply_when_done.setChecked, AppSettings.get_apply_when_done)
        self._apply_when_done.toggled.connect(
            lambda on: self._save(AppSettings.set_apply_when_done, on))
        self._bar.buttons.addWidget(self._apply_when_done)
        self._bar.buttons.addSpacing(8)
        self._generate_enhancements_btn, self._apply_btn = WideButton(210), WideButton(210)
        self._put(self._generate_enhancements_btn.setText, "enhancements.generate_btn")
        self._put(self._apply_btn.setText, "toolbar.apply_btn")
        self._generate_enhancements_btn.clicked.connect(self._on_generate_enhancements_clicked)
        self._apply_btn.clicked.connect(self.apply_requested)
        for button in (self._generate_enhancements_btn, self._apply_btn):
            button.setMinimumHeight(42)
            self._bar.buttons.addWidget(button)
        return self._bar

    def _show_bar(self) -> None:
        """The bar as things stand: the job at work, the next step there is, or
        that nothing waits. One button shows, and it does that step.

        The single chokepoint for all of it, so that the words, the buttons,
        their tooltips and colors can't drift apart. Texts are resolved via
        tr() here, so they always reflect the active language. A running job
        keeps the button off (#483), with that job's own message as its tooltip
        when it set one (set_operation_running), otherwise the lock reason: a
        setting changed meanwhile lit it again, and its click saved the Tag
        Builder pages before the one-job rule refused the run."""
        working = self._changes_locked or bool(self._operation_message)
        generate = self._needs_generating()
        apply = not working and not generate and self._needs_applying()
        line = ""
        if working:
            look, title = BUSY, self._operation_title or tr("extract.p4k_extraction_title")
            line = self._progress_text or self._operation_message or self._changes_lock_reason
        elif self._forge_state != FORGE_FRESH:
            look = IDLE if self._forge_state == FORGE_MISSING else WAITING
            title = tr(f"enhancements.forge_status_{self._forge_state}")
        elif generate or apply:
            look, title = WAITING, tr("dialogs.unapplied_changes_title")
            line = ", ".join(self._waiting())
        else:
            look, title = GOOD, tr("enhancements.forge_status_up_to_date")
            if self._apply_due is False:
                line = tr("toolbar.apply_disabled_tooltip")
        self._bar.set_look(look)
        self._bar_title.setText(title)
        # On one line beside the meter, or it would break in two for nothing.
        self._bar_title.setWordWrap(not working)
        self._bar_line.setText(line)
        self._bar_line.setVisible(bool(line))
        self._meter.setVisible(bool(self._operation_message))
        self._bar.layout().setStretch(1, 2 if self._operation_message else 1)

        button = self._generate_enhancements_btn
        button.setVisible(not apply)
        button.setEnabled(generate and not working)
        button.setToolTip(wrapped_tip(
            self._operation_message or self._changes_lock_reason if working
            else tr("enhancements.generate_enabled_tooltip") if generate
            else tr("enhancements.generate_disabled_tooltip")))
        # Dimmed while a running job keeps it disabled (#483).
        style_card_button(button, lit=generate)
        self._apply_btn.setVisible(apply)
        self._apply_btn.setToolTip(wrapped_tip(tr("toolbar.apply_enabled_tooltip")))
        style_card_button(self._apply_btn, lit=True)
        self._show_marks()
        self._show_previews()

    def _show_marks(self) -> None:
        """A dot beside each category and setting the bar names, and on the
        line of every section with one."""
        changed, sections = self._changed_keys(), set()
        if self._tag_dirty:
            kinds = self._changed_tags()
            changed |= {AppSettings.tag_config_key(kind) for kind in kinds}
            if not kinds and tr("enhancements.tag_builder_group") in self._waiting():
                sections.add(self._tag_builder_group)       # which of them, nothing says
        for section, keys, show in self._marks:
            show(bool(keys & changed))
            if keys & changed:
                sections.add(section)
        categories = (self._waiting_categories() if self._forge_state == FORGE_FRESH else ())
        for key, cb in self._enhancements_checkboxes.items():
            cb.set_waiting(key in categories)
        if categories:
            sections.add(self._enhancements_group)
        for section in (self._enhancements_group, *self._sections):
            section.set_waiting(section in sections)

    def show_progress(self, done: int, total: int, message: str) -> None:
        """How far the running job has come, from its worker's progress."""
        self._meter.show_progress(done, total)
        self.show_progress_text(message)

    def show_progress_text(self, message: str) -> None:
        if message and self._operation_message:
            # The first line of one written for the pop-up, which has room.
            self._progress_text = message.split("\n")[0]
            self._bar_line.setText(self._progress_text)

    def set_apply_due(self, due: "bool | None") -> None:
        """Whether Apply Enhancements has something to write, as the toolbar's
        button shows it. None while MainWindow is still finding out, after a
        load: the bar then says nothing about it. The same answer again
        changes nothing, and each row of a batch of edits gives it."""
        if due != self._apply_due:
            self._apply_due = due
            self._show_bar()

    # ── What the next step is ────────────────────────────────────────────────

    def _needs_generating(self) -> bool:
        """True while a generation would change something. A category that was
        only unticked needs none: Apply Enhancements sets its files aside."""
        return bool(self._set_due() or self._tag_dirty or self._newly_ticked()
                    or self._changed_settings())

    def _needs_applying(self) -> bool:
        return bool(self._apply_due) or self.has_pending_category_changes()

    def _newly_ticked(self) -> list:
        """The categories ticked on screen and not saved yet."""
        return [key for key, cb in self._enhancements_checkboxes.items()
                if cb.isChecked() and not AppSettings.get_enhancement_category_enabled(key)]

    def _waiting_categories(self) -> set:
        """The categories that wait for the bar's button."""
        boxes = self._enhancements_checkboxes
        ticked = {key for key, cb in boxes.items() if cb.isChecked()}
        categories = {key for key, cb in boxes.items()
                      if cb.isChecked() != AppSettings.get_enhancement_category_enabled(key)}
        if self._enhancements_dirty:
            if self._restored_categories:
                # The ones a saved tick turned on, while still ticked, and any
                # with a file missing. One unticked again waits for Apply
                # Enhancements alone, as any untick does: the card named the
                # whole set and asked for Generate beside a red Apply.
                categories |= {key for key in ticked if key in self._restored_categories
                               or self._files_missing(key)}
            else:
                # The ones with a file missing, or the whole set when it is
                # there but not current (cut off, or from before the last
                # extraction).
                categories |= {key for key in ticked if self._files_missing(key)} or ticked
        return categories

    def _set_due(self) -> bool:
        """Whether the set waits for a run (_enhancements_dirty). While it does
        for categories a saved tick turned on alone (_restored_categories),
        only one still ticked on screen counts: one unticked again waits for
        Apply Enhancements, which sets its files aside, and then nothing is
        due (_forget_restored_turned_off)."""
        if not self._enhancements_dirty:
            return False
        return not self._restored_categories or any(
            self._enhancements_checkboxes[key].isChecked() for key in self._restored_categories)

    def _set_enhancements_dirty(self, dirty: bool) -> None:
        """The whole set is due, or none of it: no category stands apart any
        more as one a saved tick turned on (_restored_categories)."""
        self._enhancements_dirty = dirty
        self._restored_categories = set()

    def _forget_restored_turned_off(self) -> None:
        """Drop a category turned off again from _restored_categories. With
        none left the set is the last run's again, so nothing is due for it."""
        if not self._restored_categories:
            return
        self._restored_categories = {key for key in self._restored_categories
                                     if AppSettings.get_enhancement_category_enabled(key)}
        if not self._restored_categories:
            self._enhancements_dirty = False

    def _waiting(self) -> list:
        """What waits for the bar's button, by its name on this page: the
        categories first, then the settings."""
        categories = self._waiting_categories()
        names = [label for key, label in AppSettings.ENHANCEMENT_LABELS.items()
                 if key in categories]
        names += self._changed_settings()
        if self._tag_dirty:
            names += [tr("enhancements.mt_hauling_group" if kind == MISSION_TITLES
                         else "enhancements.tag_builder_group") for kind in self._changed_tags()
                      ] or ([] if names else [tr("enhancements.tag_builder_group")])
        return list(dict.fromkeys(names))

    def _setting_names(self) -> list:
        """(settings key, its name on this page) of each setting that is saved
        as it changes and counts from the next generation on."""
        labels = tr("enhancements.mission_labels_group")
        return [
            (AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES,
             tr("enhancements.standardize_ship_names_cb")),
            (AppSettings.RS_ORE_NAME_ANNOTATIONS, tr("enhancements.rs_ore_name_annotations_cb")),
            (AppSettings.STATS_PREPEND, tr("enhancements.stats_prepend_cb")),
            *((AppSettings._MISSION_FIELD_SETTING[field], tr(key))
              for field, key in MISSION_FIELDS),
            (AppSettings.SHIPS_PER_TYPE, tr("enhancements.ships_per_type_label")),
            (AppSettings.TAG_ANNOTATE_MISSION_DESCS, tr("enhancements.annotate_mission_descs_cb")),
            *((AppSettings._MISSION_TITLE_TAG_SETTING[tag], box.text())
              for tag, box in self._titles_page.tag_boxes().items()),
            *((key, labels) for key in (*AppSettings._MISSION_HEADER_SETTING.values(),
                                        AppSettings.REP_XP_LABEL,
                                        AppSettings.MISSION_HEADER_EM_TAG)),
        ]

    def _changed_keys(self) -> set:
        """The settings the set was not generated with, by their keys."""
        now = AppSettings.generation_settings()
        return {key for key, value in self._generated_with.items()
                if key in now and now[key] != value}

    def _changed_settings(self) -> list:
        """Their names on this page."""
        changed = self._changed_keys()
        return list(dict.fromkeys(name for key, name in self._setting_names() if key in changed))

    def _changed_tags(self) -> list:
        """The kinds whose tag config is not the one the set was generated
        with. None where nothing says which, as for a set from before 4.0.1."""
        changed = []
        for kind, page in self._tag_builder_pages.items():
            made_with = self._generated_with.get(AppSettings.tag_config_key(kind))
            if made_with is not None and page.config.to_json() != made_with:
                changed.append(kind)
        return changed

    def _read_generated_with(self) -> dict:
        """What the selected language's set says it was generated with, or what
        is saved now for one that does not say."""
        return AppSettings.get_generated_with() or AppSettings.generation_settings()

    def _files_missing(self, key: str) -> bool:
        """Looks in get_enhancements_dir(), not get_cache_dir(). Those are the
        same path for English, but every other language keeps its generated
        INIs in cache/lang/{language} (get_enhancements_dir), which is where
        the generator writes them (workers.py, enh_dir). Checking the channel
        root instead answered for English no matter which language was
        selected, so a language with nothing generated could report "nothing
        to do" purely because English had been generated earlier. #363 made
        that reachable on every language switch, which is what surfaced it."""
        enh_dir = AppSettings.get_enhancements_dir()
        return any(not (enh_dir / fn).exists() for fn in self._files_for_category(key))

    def _read_forge_state(self) -> str:
        """Reads the cache folder without creating it (#494). This runs while
        the tab is built, so a folder Windows refused to create, or one on a
        drive that is gone, kept Smart Citizen from opening. A missing folder
        has no stamp, so it reads as not extracted."""
        from src.utils.pak_extractor import P4K_MTIME_STAMP, dataforge_cache_is_fresh
        forge_dir = AppSettings.get_dataforge_cache_leaf()
        p4k_path = AppSettings.get_p4k_path()
        if not (forge_dir / P4K_MTIME_STAMP).exists():
            return FORGE_MISSING
        if p4k_path.exists() and not dataforge_cache_is_fresh(p4k_path, forge_dir):
            return FORGE_OUTDATED
        return FORGE_FRESH

    def _compute_initial_enhancements_dirty(self, keys: "list[str] | None" = None) -> bool:
        """True if Generate Enhancements has work to do right now, whatever has
        changed on this tab: the DataForge cache was never extracted or is
        stale vs. Data.p4k, or an enabled category's output file doesn't exist
        yet (_files_missing).

        It also has work when a category is ticked and the selected
        language's set was not built from the current DataForge build
        (AppSettings.enhancements_built_from_current_dataforge): its last run
        was cut off or failed, or it came from older game data. That is what
        the startup check offers to regenerate, so after a Skip the button
        stays lit over the stale set instead of going grey.

        *keys* are the checkbox keys to check, the ticked ones by default
        (at startup the ticks are the saved set). A finished run
        (set_operation_idle) and a channel or language switch
        (refresh_enhancements_dirty_state) pass the saved set
        (_saved_category_keys), which is what a run builds: it saves any
        pending tick when it starts (#532). A pending tick, such as one
        turned on while a run went on, lights Generate by itself
        (_newly_ticked).
        """
        if self._read_forge_state() != FORGE_FRESH:
            return True
        if keys is None:
            keys = [key for key, cb in self._enhancements_checkboxes.items()
                    if cb.isChecked()]
        if any(self._files_missing(key) for key in keys):
            return True
        return bool(keys) and not AppSettings.enhancements_built_from_current_dataforge()

    def _saved_category_keys(self) -> list[str]:
        """The checkbox keys whose category is saved as enabled: what a
        Generate run actually builds. A run saves the ticks pending when it
        starts (apply_pending_category_changes, #532) and then reads the
        saved set, so a tick changed while it runs is not built."""
        return [key for key in self._enhancements_checkboxes
                if AppSettings.get_enhancement_category_enabled(key)]

    def mark_enhancements_dirty(self) -> None:
        """Public entrypoint for external callers (MainWindow) to flag that
        something outside this tab affects Generate Enhancements — e.g. a
        fresh base.ini extraction. A pure loc-string change (CIG renaming or
        adding flavor text to an item) doesn't touch the DataForge XML cache
        the freshness check above looks at, so without this a stale cached
        enhancement entry for that item could sit indefinitely with the
        button never lighting up to prompt a re-run."""
        self._set_enhancements_dirty(True)
        self._show_bar()

    def mark_enhancements_clean(self) -> None:
        """Public entrypoint for external callers (MainWindow) to flag that
        a Generate Enhancements run is starting, regardless of how it was
        triggered — manual click, the automated freshness check (#292), or a
        language switch's regeneration. Call at the point a run is launched,
        not on completion: set_operation_idle() only re-enables the button on
        success, it doesn't force it clean, so if a run is triggered while
        already dirty this needs to have cleared the flag first or the
        button stays lit after a successful generation. The run is handed
        the settings as they are saved now. A category ticked and not saved
        yet keeps the button lit until generation saves it when it starts
        (#532)."""
        self._set_enhancements_dirty(False)
        self._generated_with = AppSettings.generation_settings()
        self._show_bar()

    def refresh_enhancements_dirty_state(self) -> None:
        """Public entrypoint for external callers (MainWindow) to re-derive
        the Generate Enhancements button's enabled state from the current
        channel's real disk state (#273).

        _enhancements_dirty is otherwise only ever set once, at tab
        construction, then nudged True/False by discrete events. Switching the
        active channel changes what "the current channel's real disk state"
        even means — the flag needs recomputing from scratch, not left at
        whatever it held for the previous channel. Without this, switching
        to a channel that genuinely needs (re)generation left the button
        disabled (still reflecting the previous channel's now-clean state),
        so clicking it silently did nothing until the user happened to
        retoggle some checkbox that forces the flag back on.

        It judges the saved categories, as a finished run does
        (set_operation_idle). A category turned on and not saved keeps the
        button lit by itself (#532)."""
        self._generated_with = self._read_generated_with()
        self._set_enhancements_dirty(self._compute_initial_enhancements_dirty(
            self._saved_category_keys()))
        self._show_bar()

    def _live_tag_config_fingerprint(self) -> str:
        """Fingerprint the Tag Builder config as it stands in the pages right
        now — INCLUDING edits not saved yet — so a freshness check reflects
        what the user actually sees, not just what's been persisted.

        Using the live page state (not AppSettings.get_current_tag_config_
        fingerprint()) is deliberate: comparing persisted-only config against a
        channel's stamp could clear the button while unsaved edits still sit in
        the pages, silently dropping the "you have unsaved changes" signal. In
        the no-edit steady state the pages equal the persisted config, so this
        still matches the stamp the generator wrote from those same values."""
        from src.utils.tag_builder import tag_config_fingerprint
        return tag_config_fingerprint(
            {cat: page.config for cat, page in self._tag_builder_pages.items()},
            self._annotate_mission_descs_cb.isChecked())

    def refresh_tag_builder_dirty_state(self) -> None:
        """Re-derive whether the tags are those the selected language's set was
        generated with: after each edit on this tab, and for external callers
        (MainWindow) after a channel switch (#273 follow-up), an import or a
        finished run.

        Tag Builder configs are global, but the generated enhancement INIs they
        feed are per-channel. Generation stamps each channel's enhancement
        dir with a fingerprint of the tag config it was built from (see
        workers.py / AppSettings.get/set_tag_config_stamp), so this is a real
        freshness check, like refresh_enhancements_dirty_state. A missing
        stamp (channels generated before this feature) reads as stale, so
        the button stays clickable until the next generation records a stamp.

        #363 made this the single definition of "the generated INIs don't match
        the tag config", called from every point that can invalidate them
        rather than only a channel switch, so it also gained the gate below:
        being stale requires there to be something that *can* be stale. With no
        enhancement output on disk there is nothing to be out of date. An edit
        not saved yet counts there too: with every category off nothing else
        lights the button that saves it, and a restart forgets it.
        """
        stale = False
        if self._enhancements_output_exists():
            stamp = AppSettings.get_tag_config_stamp()
            stale = not stamp or stamp != self._live_tag_config_fingerprint()
        self._set_tags_dirty(stale or self._pages_differ_from_saved())

    def _set_tags_dirty(self, dirty: bool) -> None:
        self._tag_dirty = dirty
        self._show_bar()

    def _pages_differ_from_saved(self) -> bool:
        """True when a Tag Builder page holds an edit not yet saved.

        The fingerprint leaves the Armor config out while its tag is off
        (#492), so an Armor edit made in that state (brackets, mapping,
        Reset) would not change it, and a refresh would grey the button over
        an edit that is lost on restart. Comparing each page with its saved
        config keeps the "you have unsaved changes" signal for those too."""
        return any(page.config.to_json() != AppSettings.get_tag_config(cat).to_json()
                   for cat, page in self._tag_builder_pages.items())

    def _enhancements_output_exists(self) -> bool:
        """True if any enabled category has at least one generated INI on disk.

        Deliberately "any", not "all": a partially generated set is still
        output that a tag-config change can invalidate, and the missing half is
        _enhancements_dirty's business.

        Uses get_enhancements_dir() so it agrees with the stamp it gates: the
        stamp lives in that same per-language dir, and for anything but
        English it is cache/lang/{language}, not the channel root. Reading the
        root here would have suppressed the whole freshness check for a
        non-English user who had never generated English enhancements — no
        files found, so "nothing can be stale", so the stamp never read.
        """
        enh_dir = AppSettings.get_enhancements_dir()
        return any(
            (enh_dir / fn).exists()
            for key, cb in self._enhancements_checkboxes.items() if cb.isChecked()
            for fn in self._files_for_category(key)
        )

    def refresh_enhancements_status(self):
        """Read the files on disk again: after a run, a channel or data folder
        change, Clear Cache or a category saved elsewhere. A set that is not
        all there any more is a reason to generate."""
        if self._compute_initial_enhancements_dirty(self._saved_category_keys()):
            self._set_enhancements_dirty(True)
        self.refresh_forge_status()

    def refresh_forge_status(self):
        """Read the DataForge cache again. One that was fine and no longer is
        (the game was patched, or Clear Cache) is a reason to generate."""
        state = self._read_forge_state()
        if state != FORGE_FRESH and self._forge_state == FORGE_FRESH:
            self._set_enhancements_dirty(True)
        self._forge_state = state
        self._show_bar()

    # ── Operation state ───────────────────────────────────────────────────────

    def set_changes_locked(self, locked: bool, reason: str = "") -> None:
        """Lock the bar's button while an extraction or a generation runs
        (#483), shown or hidden: Generate would start a run one job at a time
        refuses. Saving a category tick is locked with it
        (apply_pending_category_changes): it renames INIs to and from
        ``.disabled`` in the folder a generation writes; a category changed
        then came back beside its ``.disabled`` copy or was restored from an
        older one, under a stamp that called the folder current. The
        checkboxes and the Tag Builder stay free: the change waits for the
        button, whose tooltip gives *reason* while locked, or the running
        job's own message when it set one."""
        self._changes_locked = locked
        self._changes_lock_reason = reason if locked else ""
        self._show_bar()

    def set_operation_running(self, message: str, title: str = ""):
        """A job with progress to show has started: *title* says which, and
        *message* is the button's tooltip and the line until it reports."""
        self._operation_message, self._operation_title = message, title
        self._progress_text = ""
        self._meter.show_progress(0, 0)
        self._show_bar()

    def set_operation_idle(self, success: bool = True):
        """Re-enable after a background run. A successful run means
        mark_enhancements_clean() already cleared the dirty flag when the
        run was launched (#292), so leave it grey unless something changed
        mid-run or the set on disk is still not current. The second is read
        from disk (_compute_initial_enhancements_dirty, the startup rule): a
        run whose final .dataforge_stamp write failed still finishes as a
        success, because set_enhancements_stamp only logs that, and the
        button must stay lit over that set, as the next start will. It only
        ever lights the button, so a change made mid-run is kept. A failed
        run re-enables unconditionally so the user has a way to retry
        without first having to touch an unrelated setting. The re-read
        judges the saved categories, which are what the run generated. The
        settings a run was handed are in the record beside its files, so one
        changed while it went on still counts as changed."""
        self._operation_message = self._operation_title = self._progress_text = ""
        self._generated_with = AppSettings.get_generated_with() or self._generated_with
        if not success or self._compute_initial_enhancements_dirty(self._saved_category_keys()):
            self._set_enhancements_dirty(True)
        self._show_bar()

    def _on_generate_enhancements_clicked(self):
        """Generate Enhancements entry point.

        Persists the current Tag Builder edits first (#215) so "what you see is
        what you generate": a user who disabled a tag and clicked Generate got
        the old tag in the output. Whether the tags are behind is read again
        when the run ends (refresh_tag_builder_dirty_state), so a run that was
        refused or failed leaves them waiting.
        """
        if self._changes_locked:
            return  # a job is running (#483): the button is locked, this is the net
        self._persist_tag_builder_state()
        self.enhancements_pipeline_requested.emit()

    # ── Enhancements ─────────────────────────────────────────────────────────

    def _build_enhancements_group(self) -> Section:
        """Every category in two columns, with its switch, its icon and what it
        is. An option that counts only with one stands under it. It folds
        away as the sections under it do, and closed its line names the
        categories that are on."""
        section = self._enhancements_group = Section()
        self._put(section.setTitle, "enhancements.enhancements_group")
        self._standardize_ship_names_check = self._new_switch(
            "standardize_ship_names", AppSettings.STANDARDIZE_EARNABLE_SHIP_NAMES,
            AppSettings.get_standardize_earnable_ship_names,
            AppSettings.set_standardize_earnable_ship_names, section, inset=INSET)
        # #331: annotates every mineable ore's own display name with its base
        # Resource Signature ("Aluminium (RS 4285)"), so the value shows up
        # everywhere the game renders that name -- including the top-right
        # mission tracker, which is the case users specifically asked for. It
        # is written with the Missions. Independent of the "Resource
        # Signatures" mission detail field: that one adds a line to the
        # mission body, this one patches the ore's own name at its source.
        # Default on -- see AppSettings.RS_ORE_NAME_ANNOTATIONS for why.
        self._rs_ore_name_annotations_check = self._new_switch(
            "rs_ore_name_annotations", AppSettings.RS_ORE_NAME_ANNOTATIONS,
            AppSettings.get_rs_ore_name_annotations, AppSettings.set_rs_ore_name_annotations,
            section, inset=INSET)
        under = {"ships": self._standardize_ship_names_check,
                 "missions": self._rs_ore_name_annotations_check}
        self._enhancements_checkboxes: dict = {}
        columns, labels = (Rows(), Rows()), AppSettings.ENHANCEMENT_LABELS
        for i, (key, name) in enumerate(labels.items()):
            rows = columns[i >= len(labels) // 2]
            rows.add(*self._new_category(key, name))
            if key in under:
                rows.add(under[key])
        # #153: place the stats block above the prose description (for ship and
        # component/weapon entries), so the useful numbers sit at the top when
        # comparing modules in the Hologlass. Baked at generation time. One for
        # the categories above it.
        stats = self._stats_prepend_check = self._new_switch(
            "stats_prepend", AppSettings.STATS_PREPEND, AppSettings.get_stats_prepend,
            AppSettings.set_stats_prepend, section)
        stats.toggled.connect(lambda _on: self._show_icon(STATS, stats))
        self._show_icon(STATS, stats)
        columns[0].add(stats)
        widest = max(cb.sizeHint().width() for cb in self._enhancements_checkboxes.values())
        for rows in columns:
            rows.set_name_width(widest)
        note = Words(NOTE_WIDTH)
        note.setMinimumHeight(26)
        self._put(note.setText, "enhancements.categories_desc")
        section.rows.addWidget(note)
        section.rows.addLayout(Beside(*columns, gap=HALF_GAP, line_gap=0, slack=(100, 100)))
        # Open at the start: these are the tab's main switches.
        section.set_open(True)
        return section

    def _new_category(self, key: str, name: str) -> tuple:
        """A category's switch, and what it is, which works as the switch does."""
        cb = self._enhancements_checkboxes[key] = WrappingCheckBox(name)
        _bold(cb)
        cb.setChecked(AppSettings.get_enhancement_category_enabled(key))
        cb.toggled.connect(self._on_category_checkbox_changed)
        self._show_icon(key, cb)
        about = Words()
        self._put(about.setText, f"enhancements.cat_desc_{key}")
        self._put(cb.setAccessibleDescription, f"enhancements.cat_desc_{key}")
        about.clicked.connect(cb.click)
        return cb, about

    def _new_switch(self, name: str, key: str, saved, save,
                    section: "Section | None" = None, inset: int = 0) -> WrappingCheckBox:
        """The setting *key*, which is saved as it changes and counts from the
        next generation on."""
        cb = WrappingCheckBox(inset=inset)
        self._put(cb.setText, f"enhancements.{name}_cb")
        self._put_tip(f"enhancements.{name}_tooltip", cb)
        self._keep(cb.setChecked, saved)
        cb.toggled.connect(lambda checked: self._save(save, checked))
        self._mark(section, [key], cb.set_waiting)
        return cb

    def _save(self, save, value) -> None:
        if not self._reloading:
            save(value)
            self._show_bar()

    def _show_icon(self, key: str, switch: QCheckBox) -> None:
        """A switch's icon, in the theme's accent while it is on."""
        color = get_title_color() if switch.isChecked() else QApplication.palette().color(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText).name()
        switch.setIcon(QIcon(path_pixmap(ICONS[key](), color)))

    def _sync_switches(self) -> None:
        """The icons, and what counts only with a category greyed out while it
        is off. Not its tags and the mission labels, which other categories'
        texts have too."""
        for key, cb in (*self._enhancements_checkboxes.items(), (STATS, self._stats_prepend_check)):
            self._show_icon(key, cb)
        for key, parts in (("ships", (self._standardize_ship_names_check,)),
                           ("missions", (self._rs_ore_name_annotations_check,
                                         self._details_group, self._titles_page))):
            for counts_with_it in parts:
                counts_with_it.setEnabled(self._enhancements_checkboxes[key].isChecked())

    def has_pending_category_changes(self) -> bool:
        """True when any category checkbox differs from the saved set."""
        return any(
            cb.isChecked() != AppSettings.get_enhancement_category_enabled(key)
            for key, cb in self._enhancements_checkboxes.items()
        )

    def has_pending_unticks(self) -> bool:
        """True when a category saved as on is unticked on screen. Apply
        Enhancements sets its files aside, so MainWindow lights Apply for it,
        also beside a category ticked on, whose next step is Generate."""
        return any(
            not cb.isChecked() and AppSettings.get_enhancement_category_enabled(key)
            for key, cb in self._enhancements_checkboxes.items()
        )

    def pending_unticked_file_keys(self) -> set[str]:
        """The enhancement file keys of every category saved as enabled but
        unticked on screen and not saved yet (#532)."""
        return {
            file_key
            for key, cb in self._enhancements_checkboxes.items()
            if not cb.isChecked() and AppSettings.get_enhancement_category_enabled(key)
            for file_key in AppSettings.ENHANCEMENT_CATEGORY_FILES.get(key, [key])
        }

    def _on_category_checkbox_changed(self):
        """Tell MainWindow (category_ticks_changed) and show the next step. One
        ticked lights Generate, one only unticked lights Apply Enhancements,
        and ticks put back to the saved set light neither, unless another
        change did (#532)."""
        self._sync_switches()
        self._show_bar()
        self.category_ticks_changed.emit(self.has_pending_category_changes())

    def apply_pending_category_changes(self, *, reload: bool = True) -> bool:
        """Save the category ticks on screen when they differ from the saved
        set, and return whether anything was saved (#532). *reload* re-merges
        the table afterwards. Generation passes False and reloads the table
        itself when its run ends, failed or not.

        Generation, Apply Enhancements, Export Settings and Preview Apply
        call this first, so they build, write, back up and preview what the
        checkboxes show, the rule #215 gave Generate for the Tag Builder.
        While a tick is pending, Apply Enhancements stays red
        (category_ticks_changed). Only a button of its own used to save a
        tick: a user who unticked Commodities and went straight to Generate
        and Apply Enhancements kept its tags in game, with Apply
        Enhancements green, and leaving the tab quietly put the tick back.

        While a job runs (#483) it saves nothing and the tick stays pending:
        the renames would land in the folder a generation writes. A
        generation's own launch is not a job yet, so it always saves."""
        if self._changes_locked or not self.has_pending_category_changes():
            return False
        self._save_category_state()
        if reload:
            self.merge_requested.emit()
        return True

    def _save_category_state(self):
        """Save every checkbox state and disable or restore its enhancement
        files, without the reload. Generate is lit afterwards when one was
        turned on, since its files may be missing or set aside from an older
        run; the files of one turned off are just set aside (#532). A
        generation that saves the ticks builds them, and its launch leaves
        Generate clean. While the set is due for those alone, the card names
        them: it named every ticked category, so Apply Enhancements, which saves
        a tick, put Gear on the card beside Ship Items (found in testing)."""
        newly = self._newly_ticked()
        if newly:
            if not self._enhancements_dirty or self._restored_categories:
                self._restored_categories |= set(newly)
            self._enhancements_dirty = True
        for key, cb in self._enhancements_checkboxes.items():
            now_enabled = cb.isChecked()
            AppSettings.set_enhancement_category_enabled(key, now_enabled)

            # Per-language, like every other enhancement-file path (#363).
            # This one MUTATES files, so reading the channel root here did
            # more than answer the wrong question: a user on a non-English
            # language toggling a category renamed the ENGLISH INIs to
            # .disabled and back, while their own language's files, the ones
            # the checkbox appears to control, were never touched. The toggle
            # silently did nothing for them and quietly vandalised English.
            enh_dir = AppSettings.get_enhancements_dir()
            # Apply to all files mapped to this checkbox key
            for filename in self._files_for_category(key):
                active_file = enh_dir / filename
                disabled_file = enh_dir / (filename + ".disabled")

                if not now_enabled and active_file.exists():
                    try:
                        # Windows rename() fails when the target exists, and a
                        # stale .disabled is reachable: anyone who hit the bug
                        # above has an orphaned English .disabled, and
                        # regenerating recreates the active file beside it.
                        # Without this the next disable raises, gets logged,
                        # and the toggle appears to do nothing.
                        disabled_file.unlink(missing_ok=True)
                        active_file.rename(disabled_file)
                        logger.info(f"Disabled enhancement file: {filename}")
                    except OSError as e:
                        logger.warning(f"Failed to disable {filename}: {e}")

                elif now_enabled and not active_file.exists() and disabled_file.exists():
                    try:
                        disabled_file.rename(active_file)
                        logger.info(f"Restored enhancement file: {filename}")
                    except OSError as e:
                        logger.warning(f"Failed to restore {filename}: {e}")

        self._forget_restored_turned_off()
        self.refresh_enhancements_status()

    @staticmethod
    def _files_for_category(key: str) -> list[str]:
        """Return the enhancement filenames controlled by a checkbox key."""
        file_keys = AppSettings.ENHANCEMENT_CATEGORY_FILES.get(key, [key])
        return [AppSettings.ENHANCEMENTS_FILES[fk] for fk in file_keys]

    def revert_category_checkboxes(self, keys=None):
        """Reset checkboxes to match the saved settings: every one after
        Import Settings saved new ones, or only *keys*, the categories the
        enhancement category question offered and saved. A tick pending on
        any other stays, as it does when the tab is left (#532): generation,
        Apply Enhancements, Export Settings and Preview Apply save it first."""
        for key, cb in self._enhancements_checkboxes.items():
            if keys is not None and key not in keys:
                continue
            cb.blockSignals(True)
            cb.setChecked(AppSettings.get_enhancement_category_enabled(key))
            cb.blockSignals(False)
        self._forget_restored_turned_off()
        # One just saved as on may have no files yet.
        if self._compute_initial_enhancements_dirty(self._saved_category_keys()):
            self._set_enhancements_dirty(True)
        self._sync_switches()
        self._show_bar()

    # ── Missions: the detail fields (#121) and the labels ────────────────────

    def _build_missions_section(self) -> Section:
        """What a mission's text says, and what the parts of it are called."""
        section = self._missions_section = Section()
        section.setTitle(AppSettings.ENHANCEMENT_LABELS["missions"])
        self._details_group = self._build_details_group(section)
        self.mission_labels_group = self._build_mission_labels_group(section)
        section.rows.addLayout(Beside(self._details_group, self.mission_labels_group))
        return section

    def _build_details_group(self, section: Section) -> TitledBox:
        """Granular show/hide for each line the generator adds to a mission
        DETAILS body. Persisted on toggle; baked at generation time, so a
        change takes effect on the next Generate Enhancements run."""
        # Issue #31 follow-up: whether the component tag is woven into the
        # POTENTIAL BLUEPRINTS lists, and the armor weight tag there too while
        # Armor > Weight is on (#492). Default ON preserves v1.4.0 behavior.
        # When off, mission bodies render bare names ("Norfield") even though
        # the same item on the strings tab still shows the configured tag.
        annotate = self._annotate_mission_descs_cb = WrappingCheckBox(inset=INSET)
        self._put(annotate.setText, "enhancements.annotate_mission_descs_cb")
        self._put_tip("enhancements.annotate_mission_descs_tooltip", annotate)
        self._keep(annotate.setChecked, AppSettings.get_tag_annotate_mission_descs)
        annotate.toggled.connect(self._on_annotate_toggled)
        self._mark(section, [AppSettings.TAG_ANNOTATE_MISSION_DESCS], annotate.set_waiting)

        columns = Rows(), Rows()
        self._mission_field_checkboxes: dict = {}
        for i, (field, key) in enumerate(MISSION_FIELDS):
            cb = WrappingCheckBox()
            self._keep(cb.setChecked, lambda f=field: AppSettings.get_mission_detail_fields()[f])
            cb.toggled.connect(lambda on, f=field: self._save(
                lambda value: AppSettings.set_mission_detail_field(f, value), on))
            self._put(cb.setText, key)
            # "ace" gets a dedicated tooltip (it shares its settings key with
            # the unrelated [ACE] title tag, so the distinction needs
            # spelling out); every other field gets the generic template.
            self._put(lambda name, w=cb, f=field: w.setToolTip(wrapped_tip(
                tr("enhancements.mission_field_ace_tooltip") if f == "ace" else
                tr("enhancements.mission_field_default_tooltip", label=name))), key)
            self._mission_field_checkboxes[field] = cb
            self._mark(section, [AppSettings._MISSION_FIELD_SETTING[field]], cb.set_waiting)
            rows = columns[i >= len(MISSION_FIELDS) // 2]
            rows.add(_side_by_side(cb, self._build_ships_per_type(section, cb))
                     if field == "spawns" else cb)
            if field == "blueprints":
                rows.add(annotate)
        return self._box(
            "enhancements.mission_detail_fields_heading", "enhancements.mission_detail_fields_note",
            Beside(*columns, gap=HALF_GAP, line_gap=0))

    def _on_annotate_toggled(self, on: bool) -> None:
        if not self._reloading:
            AppSettings.set_tag_annotate_mission_descs(on)
            # It is part of the tag config's fingerprint.
            self.refresh_tag_builder_dirty_state()

    @staticmethod
    def _ships_per_type_text(value: str) -> str:
        """A Ships per type choice as the dropdown shows it: the number, or
        the translated All."""
        return tr("enhancements.ships_per_type_all") if value == "all" else value

    def _build_ships_per_type(self, section: Section, hostiles_box: QCheckBox) -> QWidget:
        """The Ships per type label and dropdown: how many ships a type lists
        under Ship types (AppSettings.SHIPS_PER_TYPE_CHOICES, 8 by default,
        All for every ship). Greyed out while Hostiles is unticked, since it
        has nothing to shape."""
        label, combo = QLabel(), RowPicker()
        for value in AppSettings.SHIPS_PER_TYPE_CHOICES:
            combo.addItem(self._ships_per_type_text(value), userData=value)
        self._keep(lambda value: combo.setCurrentIndex(max(combo.findData(value), 0)),
                   AppSettings.get_ships_per_type)
        self._put(label.setText, "enhancements.ships_per_type_label")
        every = combo.findData("all")
        self._put(lambda text: combo.setItemText(every, text), "enhancements.ships_per_type_all")
        self._put_tip("enhancements.ships_per_type_tooltip", label, combo)
        for widget in (label, combo):
            widget.setEnabled(hostiles_box.isChecked())
            hostiles_box.toggled.connect(widget.setEnabled)
        combo.currentIndexChanged.connect(lambda i: self._save(
            AppSettings.set_ships_per_type, combo.itemData(i)))
        self._ships_per_type_label = label
        self._ships_per_type_combo = combo
        dot = Dot()
        self._mark(section, [AppSettings.SHIPS_PER_TYPE], dot.setVisible)
        return _side_by_side(dot, label, combo, gap=6)

    def _build_mission_labels_group(self, section: Section) -> TitledBox:
        rows = Rows()
        self._header_inputs: dict[str, QLineEdit] = {}
        for name, key in MISSION_LABELS:
            inp = self._header_inputs[name] = QLineEdit()
            self._keep(inp.setText, lambda n=name: AppSettings.get_mission_headers()[n])
            inp.editingFinished.connect(lambda n=name: self._save_mission_header(n))
            rows.add(self._label(key), inp, keep_small=True)
        self._rep_xp_label_input = QLineEdit()
        self._keep(self._rep_xp_label_input.setText, AppSettings.get_rep_xp_label)
        self._put_tip("enhancements.rep_xp_label_tooltip", self._rep_xp_label_input)
        # Shown as it is typed, saved once it is done.
        self._rep_xp_label_input.textEdited.connect(lambda _text: self._show_previews())
        self._rep_xp_label_input.editingFinished.connect(self._save_rep_xp_label)
        rows.add(self._label("enhancements.mission_label_xp"), self._rep_xp_label_input,
                 keep_small=True)
        for inp in (*self._header_inputs.values(), self._rep_xp_label_input):
            inp.setFixedWidth(FIELD_WIDTH)
        # #164: show what the tags actually do in-game (EM3 underlines, EM4
        # renders blue) instead of the opaque EM3/EM4 names. The stored value
        # stays the EM tag, so the generator output is unchanged.
        self._header_em_buttons = JoinedButtons(
            (tag, "") for tag in AppSettings.MISSION_HEADER_EM_TAGS)
        self._keep(self._header_em_buttons.set_current, AppSettings.get_mission_header_em_tag)
        for tag, key in (("EM3", "enhancements.em_label_underline"),
                         ("EM4", "enhancements.em_label_blue_text")):
            self._put(lambda text, t=tag: self._header_em_buttons.set_text(t, text), key)
        self._put_tip("enhancements.header_em_tooltip", self._header_em_buttons)
        self._header_em_buttons.picked.connect(
            lambda tag: self._save(AppSettings.set_mission_header_em_tag, tag))
        rows.add(self._label("enhancements.mission_label_header_style"), self._header_em_buttons)
        group = self._box("enhancements.mission_labels_group", "", rows)
        self._mark(section, (*AppSettings._MISSION_HEADER_SETTING.values(),
                             AppSettings.REP_XP_LABEL, AppSettings.MISSION_HEADER_EM_TAG),
                   group.set_waiting)
        return group

    def _save_rep_xp_label(self):
        label = self._rep_xp_label_input.text().strip() or AppSettings.DEFAULT_REP_XP_LABEL
        self._rep_xp_label_input.setText(label)
        AppSettings.set_rep_xp_label(label)
        self._show_bar()

    def _save_mission_header(self, name: str):
        inp = self._header_inputs[name]
        # A header cannot be left out, so an emptied box goes back to the last one.
        text = inp.text().strip() or AppSettings.get_mission_headers()[name]
        inp.setText(text)
        AppSettings.set_mission_header(name, text)
        self._show_bar()

    # ── Mission Titles ───────────────────────────────────────────────────────

    def _build_titles_section(self) -> Section:
        section = self._titles_section = Section()
        section.setTitle(_CATEGORY_LABELS[MISSION_TITLES])
        page = self._titles_page = _MissionTitlesPage(AppSettings.get_tag_config(MISSION_TITLES))
        self._tag_builder_pages[MISSION_TITLES] = page
        page.config_changed.connect(self._on_tags_edited)
        # One of the tags on a mission's title, which is saved already.
        page.title_tag_changed.connect(lambda _tag: self._show_bar())
        page.bp_complete_tag_changed.connect(self.bp_complete_tag_changed)
        self._mark(section, [AppSettings.tag_config_key(MISSION_TITLES)],
                   page.hauling_box.set_waiting)
        for tag, box in page.tag_boxes().items():
            self._mark(section, [AppSettings._MISSION_TITLE_TAG_SETTING[tag]], box.set_waiting)
        section.rows.addWidget(page)
        return section

    # ── Tag Builder (issue #31) ──────────────────────────────────────────────

    def _build_tag_builder_section(self) -> Section:
        """What the bracketed tags on the names are made of, one kind of item
        at a time: the element list (reorderable via the ▲/▼ buttons),
        per-element styles and the separator/enclosing/placement choices. An
        edit stays on the page until Generate Enhancements saves and builds
        it."""
        section = self._tag_builder_group = Section()
        section.rows.setSpacing(8)
        self._put(section.setTitle, "enhancements.tag_builder_group")
        desc = Words()
        self._put(desc.setText, "enhancements.tags_desc")
        section.rows.addWidget(desc)
        kinds = self._kind_buttons = JoinedButtons(
            ((kind, _CATEGORY_LABELS[kind]) for kind in KINDS), marks=True)
        section.rows.addWidget(kinds)
        # As high as the highest of them, so that nothing moves with the pick.
        stack = QStackedWidget()
        for kind in KINDS:
            page = self._tag_builder_pages[kind] = _TagBuilderPage(
                kind, AppSettings.get_tag_config(kind))
            page.config_changed.connect(self._on_tags_edited)
            self._mark(section, [AppSettings.tag_config_key(kind)],
                       lambda waiting, k=kind: kinds.set_waiting(k, waiting))
            stack.addWidget(page)
        kinds.picked.connect(
            lambda kind: stack.setCurrentWidget(self._tag_builder_pages[kind]))
        section.rows.addWidget(stack)
        self._reset_tag_btn = self._reset_button(
            "enhancements.reset_tag_tooltip", self._reset_all_tag_builder_pages)
        section.rows.addWidget(self._reset_tag_btn, 0, Qt.AlignmentFlag.AlignRight)
        return section

    def _on_tags_edited(self) -> None:
        """A tag config changed on its page, where it waits for the next
        generation."""
        if not self._reloading:
            self.refresh_tag_builder_dirty_state()

    def _persist_tag_builder_state(self) -> None:
        """Save every Tag Builder page's TagConfig to settings, so that the
        on-screen Tag Builder state is what gets generated (#215) and what
        Export Settings backs up: a toggled-off label (e.g. the commodity CF
        flag) can't linger just because the config wasn't saved first."""
        for cat, page in self._tag_builder_pages.items():
            AppSettings.set_tag_config(cat, page.config)
        logger.info("Tag Builder: saved configs for %s", ", ".join(self._tag_builder_pages))

    def reload_tag_builder_from_settings(self) -> None:
        """Re-read every Tag Builder page, and every other setting the tab
        shows but the category ticks (:meth:`revert_category_checkboxes`),
        discarding UI state.

        Import Settings rewrites the settings underneath a tab that was built
        at launch, so the on-screen pages still hold the *pre-import* config.
        That stale state is not just cosmetic: the next
        ``_persist_tag_builder_state()`` — reachable from Generate Enhancements
        *and* Export Settings — would write it back over everything the import
        just restored. Refreshing here keeps the widgets and settings in
        agreement, so neither path can resurrect the old config (and a user who
        picks "Restart Later" sees their imported tags immediately).
        """
        self._reloading = True
        try:
            for cat, page in self._tag_builder_pages.items():
                page.apply_config(AppSettings.get_tag_config(cat))
            self._loaded_prefix = AppSettings.get_favorite_prefix()
            for show, saved in self._settings_shown:
                show(saved())
        finally:
            self._reloading = False
        self._mark_prefix_dirty()
        # #363: nothing is *unsaved* now, but an import that changes the tag
        # config leaves the generated INIs built from the pre-import one.
        self.refresh_tag_builder_dirty_state()
        logger.info("Tag Builder: reloaded configs from settings for %s",
                    ", ".join(self._tag_builder_pages))

    def flush_pending_tag_edits(self) -> None:
        """Persist on-screen Tag Builder edits *without* regenerating.

        Same "what you see is what you save" contract as Generate
        Enhancements (#215), for callers that need settings to match the UI
        but must not kick off the pipeline. Export Settings uses this so a
        backup captures the Tag Builder state the user is looking at, not
        whatever was last generated. #363: persisting is not regenerating, so
        the bar goes on saying that the output is behind.
        """
        self._persist_tag_builder_state()
        self.refresh_tag_builder_dirty_state()

    def _reset_all_tag_builder_pages(self):
        """Reset every kind's tag config back to its built-in default, on the
        pages only: like any edit, it waits for Generate Enhancements. The
        Mission Titles have a Reset of their own."""
        for kind, page in self._tag_builder_pages.items():
            if kind != MISSION_TITLES:
                page.reset_to_defaults()

    # ── Favorites ─────────────────────────────────────────────────────────────

    def _build_favorites_section(self) -> Section:
        section = self._favorites_group = Section()
        self._put(section.setTitle, "enhancements.favorites_group")
        self._star, desc = QLabel(), Words()
        self._put(desc.setText, "enhancements.favorites_desc")
        combo = self.favorite_prefix_combo = RowPicker()
        self._put_tip("enhancements.favorite_prefix_tooltip", combo)
        combo.addItem("  (space)", userData=" ")
        for code in range(33, 65):
            combo.addItem(chr(code), userData=chr(code))
        self._keep(lambda prefix: combo.setCurrentIndex(max(combo.findData(prefix), 0)),
                   AppSettings.get_favorite_prefix)
        combo.currentIndexChanged.connect(self._on_prefix_picked)
        combo.view().setMinimumWidth(combo.sizeHint().width() + 20)
        self._apply_prefix_btn = WideButton(BUTTON_WIDTH)
        self._put(self._apply_prefix_btn.setText, "enhancements.apply_btn")
        self._apply_prefix_btn.clicked.connect(self._apply_favorite_prefix)
        self._set_prefix_btn_dirty(False)
        line = QHBoxLayout()
        line.setSpacing(GAP)
        for widget in (self._star, desc, self._label("enhancements.sort_prefix_label"), combo,
                       self._apply_prefix_btn):
            line.addWidget(widget, int(widget is desc))
        section.rows.addLayout(line)
        return section

    def _set_prefix_btn_dirty(self, dirty: bool) -> None:
        """Single chokepoint for the button's enabled state, tooltip, and
        text color so none of the three can drift apart. Resolved via tr() here
        so they always reflect the active language."""
        self._prefix_dirty = dirty
        self._apply_prefix_btn.setEnabled(dirty)
        self._apply_prefix_btn.setToolTip(
            tr("enhancements.prefix_enabled_tooltip") if dirty
            else tr("enhancements.prefix_disabled_tooltip")
        )
        self._apply_prefix_btn.setStyleSheet(
            f"QPushButton {{ padding: 3px {BUTTON_GAP}px; }}"
            + (needs_apply_style() if dirty else ""))

    def _mark_prefix_dirty(self) -> None:
        """Recompute dirty state whenever the prefix combo selection
        changes — dirty only when it actually differs from what's saved."""
        self._set_prefix_btn_dirty(self.favorite_prefix_combo.currentData() != self._loaded_prefix)

    def _on_prefix_picked(self) -> None:
        if not self._reloading:
            self._mark_prefix_dirty()

    def _apply_favorite_prefix(self):
        new_prefix = self.favorite_prefix_combo.currentData()
        if not new_prefix:
            return

        old_prefix = self._loaded_prefix

        if new_prefix != old_prefix:
            overrides_path = AppSettings.get_user_ini_path()
            if overrides_path.exists():
                try:
                    lines = overrides_path.read_text(encoding="utf-8").splitlines()
                    updated = []
                    migrated = 0
                    for line in lines:
                        if "=" in line:
                            key, _, value = line.partition("=")
                            if value.startswith(old_prefix):
                                value = new_prefix + value[len(old_prefix):]
                                migrated += 1
                            updated.append(f"{key}={value}")
                        else:
                            updated.append(line)
                    # In one step, as every user.ini write is, so a failed
                    # write keeps the old file (#531).
                    write_user_ini_text(overrides_path, "\n".join(updated))
                    logger.info(f"Migrated {migrated} favorites from '{old_prefix}' to '{new_prefix}'")
                except Exception as e:
                    logger.exception(f"Failed to migrate favorites: {e}")
                    QMessageBox.critical(self, tr("dialogs.error_title"), f"Failed to update favorites: {e}")
                    return

        AppSettings.set_favorite_prefix(new_prefix)
        self._loaded_prefix = new_prefix
        self._set_prefix_btn_dirty(False)
        self._show_previews()
        # Hand the old/new prefix to MainWindow so it can re-prefix in-memory
        # favourites before the reload (see signal doc). Emitting merge_requested
        # alone would let the pending-edit snapshot restore the old prefix.
        self.favorite_prefix_changed.emit(old_prefix, new_prefix)

    # ── The previews ──────────────────────────────────────────────────────────

    def _show_previews(self) -> None:
        """What the settings on screen do, saved or not, on the line of each
        section, and for the titles on the page too. Each kind of tag has its
        own on its page."""
        ticked = {key for key, cb in self._enhancements_checkboxes.items() if cb.isChecked()}
        self._enhancements_group.set_summary(dim(", ".join(
            cb.text() for cb in self._enhancements_checkboxes.values() if cb.isChecked())))
        self._missions_section.set_summary(dim(", ".join(
            cb.text() for cb in self._mission_field_checkboxes.values() if cb.isChecked())))
        page = self._titles_page
        title = (haul_title(page.config, self._rep_tag()) if "missions" in ticked
                 else stock_haul_title())
        self._titles_section.set_summary(title)
        page.show_preview(title)
        self._tag_builder_group.set_summary("    ".join(
            tagged_name(kind, self._tag_builder_pages[kind].config) for kind in KINDS
            if WRITTEN_WITH[kind] in ticked
            and tag_of(kind, self._tag_builder_pages[kind].config)))
        self._favorites_group.set_summary(starred_ship(self._loaded_prefix))

    def _rep_tag(self) -> str:
        """What the Rep Tag says on the sample haul, "" while it is off."""
        tags = self._titles_page.title_tags()
        if not tags["rep"]:
            return ""
        label = self._rep_xp_label_input.text().strip() or AppSettings.DEFAULT_REP_XP_LABEL
        return f"{HAUL_REP} {label}" + (f" ({HAUL_TRACK})" if tags["rep_track"] else "")

    # ── Retranslation ─────────────────────────────────────────────────────────

    def retranslate_ui(self) -> None:
        """Re-apply tr() to every text-bearing widget after a language switch."""
        super().retranslate_ui()
        for page in self._tag_builder_pages.values():
            page.retranslate_ui()
        self._set_prefix_btn_dirty(self._prefix_dirty)
        self._show_bar()
        renew_sizes(self._settings)


# ── Tag Builder helpers ──────────────────────────────────────────────────────
# Row + page widgets live alongside the tab. The mapping editor
# (TagMappingDialog) is in its own module because it's a modal dialog and gets
# reused by all the pages.

class _ElementRow(_Texts, QWidget):
    """One element row inside a category's reorderable container.

    Holds the live ``ElementSpec`` from the parent's ``TagConfig`` so toggle
    + style-change events mutate the config in place. The page listens to
    ``changed``, to ``edit_mapping_requested`` to open the
    ``TagMappingDialog``, and to ``move_up`` / ``move_down`` to swap rows in
    the element list.
    """

    changed = pyqtSignal()
    edit_mapping_requested = pyqtSignal()
    move_up = pyqtSignal()
    move_down = pyqtSignal()

    # Sample raw value used to build dynamic style-dropdown labels for
    # mapped kinds. Picked to match the values in
    # enhancement_preview.TAG_VALUES so the dropdown's parenthetical hint
    # matches what the user sees in the preview beside it. Unmapped kinds
    # (size, grade) ignore this and use the static STYLES_BY_KIND labels.
    _SAMPLE_MAPPED_RAW: dict[str, str] = {
        "class":      "Military",
        "ordinance":  "Infrared",
        "damage":     "Energy",
        "type":       "Shield Generator",
        "label":      "Crafting",
        "collection": "Collection",
        "weight":     "Heavy",
    }

    def __init__(self, spec, mapping: dict | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec  # ElementSpec from src.utils.tag_builder
        self._mapping = mapping or {}
        # Lock vertical size so the page's layout can't stretch a single row
        # — that's the symptom that produced the overlapping-text bug.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GAP)

        # Up/down reorder buttons, leading the row so users can't miss them.
        # QPushButton (not QToolButton) so they have visible chrome under
        # every theme; explicit width to keep them stacked tightly.
        move_buttons = QHBoxLayout()
        move_buttons.setSpacing(4)
        row.addLayout(move_buttons)
        self.up_btn, self.down_btn = QPushButton("▲"), QPushButton("▼")
        for button, tip, move in (
                (self.up_btn, "enhancements.tag_move_up_tooltip", self.move_up),
                (self.down_btn, "enhancements.tag_move_down_tooltip", self.move_down)):
            self._put(button.setToolTip, tip)
            button.setFixedSize(28, 24)
            button.clicked.connect(move.emit)
            move_buttons.addWidget(button)

        self.enable_cb = WrappingCheckBox(ELEMENT_LABELS.get(spec.kind, spec.kind), marks=False)
        self.enable_cb.setChecked(spec.enabled)
        self._put(self.enable_cb.setToolTip, "enhancements.tag_untick_exclude_tooltip")
        self.enable_cb.toggled.connect(self._on_enabled_toggled)
        row.addWidget(self.enable_cb)

        # Empty for a kind this version does not know (a config from a newer one).
        self.style_combo = RowPicker()
        for style_key, style_label in STYLES_BY_KIND.get(spec.kind, ()):
            self.style_combo.addItem(
                self._build_style_label(spec.kind, style_key, style_label), userData=style_key)
        self.style_combo.setCurrentIndex(max(self.style_combo.findData(spec.style), 0))
        if self.style_combo.currentData() is not None:
            self.spec.style = self.style_combo.currentData()
        self.style_combo.currentIndexChanged.connect(self._on_style_changed)
        # Dimmed with its element off, so disabled state is visually obvious.
        self.style_combo.setEnabled(spec.enabled)
        row.addWidget(self.style_combo)

        # Only kinds backed by the per-category variant mapping get the
        # mapping-edit button — size and grade are derived from raw values
        # and have nothing user-editable beyond style.
        self.edit_btn = None
        if spec.kind in MAPPED_KIND_NAMES:
            self.edit_btn = WideButton(MAPPING_WIDTH)
            self._put(self.edit_btn.setText, "enhancements.tag_edit_mapping_row_btn")
            self._put_tip(self._mapping_tooltip_key(spec.kind), self.edit_btn)
            self.edit_btn.clicked.connect(self.edit_mapping_requested.emit)
            row.addWidget(self.edit_btn)

        row.addStretch()

    @staticmethod
    def _mapping_tooltip_key(kind: str) -> str:
        return {
            "ordinance": "enhancements.tag_mapping_tooltip_ordinance",
            "damage": "enhancements.tag_mapping_tooltip_damage",
            "type": "enhancements.tag_mapping_tooltip_type",
            "label": "enhancements.tag_mapping_tooltip_label",
            "collection": "enhancements.tag_mapping_tooltip_collection",
            "weight": "enhancements.tag_mapping_tooltip_weight",
        }.get(kind, "enhancements.tag_mapping_tooltip_default")

    def _on_enabled_toggled(self, checked: bool):
        self.spec.enabled = bool(checked)
        self.style_combo.setEnabled(checked)
        self.changed.emit()

    def _on_style_changed(self, _idx: int):
        data = self.style_combo.currentData()
        if data is not None:
            self.spec.style = data
            self.changed.emit()

    def set_move_enabled(self, can_up: bool, can_down: bool) -> None:
        self.up_btn.setEnabled(can_up)
        self.down_btn.setEnabled(can_down)

    def _build_style_label(self, kind: str, style_key: str, fallback: str) -> str:
        """Return the dropdown label for a style.

        For mapped kinds (class/ordinance/damage), build the label from the
        current user mapping so an edit like Military Short → "ML" shows up
        as "Short (ML)" instead of the baked-in "Short (M)". For unmapped
        kinds (size/grade) the static STYLES_BY_KIND label is the natural
        thing to show.
        """
        sample = self._SAMPLE_MAPPED_RAW.get(kind)
        if sample is None:
            return fallback
        variants = self._mapping.get(sample)
        if not variants:
            return fallback
        idx_by_style = {"short": 0, "med": 1, "long": 2}
        idx = idx_by_style.get(style_key, 1)
        try:
            variant_text = variants[idx]
        except IndexError:
            return fallback
        # Strip the parenthetical sample from the fallback label
        # ("Short (M)" → "Short") and re-attach with the live mapping value.
        base = fallback.split(" (")[0]
        return f"{base} ({variant_text})"


class _TagPage(_Texts, QWidget):
    """The controls of one category's TagConfig, which they change in place."""

    # Fired on every user-driven config mutation (never during construction)
    # so the tab can show that the tags are waiting.
    config_changed = pyqtSignal()

    def __init__(self, category: str, config: TagConfig, parent: QWidget | None = None):
        super().__init__(parent)
        self.category = category
        self.config = config

    def _picker(self, field: str, choices) -> RowPicker:
        """A dropdown of the config's *field*. *choices* is one of
        tag_builder's option tables, (key, label, ...) each. "None" is offered
        as a separator for every category, commodities included: a deliberate
        no-separator commodity tag renders "[CFCollection]". A legacy leftover
        "none" is upgraded once to "pipe" by AppSettings.get_tag_config so
        existing users don't regress (#97)."""
        combo = RowPicker()
        for key, label, *_rest in choices:
            combo.addItem(label, userData=key)
        self._select(combo, getattr(self.config, field))
        combo.currentIndexChanged.connect(
            lambda i: self._set_field(field, combo.itemData(i)))
        return combo

    def _select(self, combo: QComboBox, key: str) -> None:
        """Show *key* as the one picked, without the signal of a change."""
        combo.blockSignals(True)
        combo.setCurrentIndex(max(combo.findData(key), 0))
        combo.blockSignals(False)

    def _set_field(self, field: str, value) -> None:
        setattr(self.config, field, value)
        self.config_changed.emit()

    def reset_to_defaults(self) -> None:
        self.apply_config(default_config(self.category))

    def apply_config(self, cfg: TagConfig) -> None:
        """Adopt *cfg* as this page's config and resync every widget to it: a
        fresh default for Reset, the imported one for Import Settings. Without
        the second the page kept the pre-import config in memory, and the next
        Generate / Export wrote that stale state straight over the imported
        one."""
        self.config = cfg
        self._show_config()
        self.config_changed.emit()


class _TagBuilderPage(_TagPage):
    """One kind's Tag Builder page: the element list, and beside it the choices
    for the separator, the brackets and the place of the tag, over a preview."""

    # Fixed pixel height for each row widget; pinned on the row itself
    # so the page's layout can't stretch it on first show.
    _ROW_H = 34

    def __init__(self, category: str, config: TagConfig, parent: QWidget | None = None):
        super().__init__(category, config, parent)
        self._rows: list[_ElementRow] = []
        elements = QWidget()
        self._rows_column = QVBoxLayout(elements)
        self._rows_column.setContentsMargins(0, 0, 0, 0)
        self._rows_column.setSpacing(0)
        self._rows_column.addStretch()
        self._repopulate_list()

        self.sep_combo = self._picker("separator", SEPARATORS)
        self.enc_combo = self._picker("enclosing", enclosings_for(category))
        self.placement_combo = self._picker("placement", PLACEMENTS)
        pickers = [("enhancements.tag_separator_label", self.sep_combo),
                   ("enhancements.tag_enclosing_label", self.enc_combo),
                   ("enhancements.tag_placement_label", self.placement_combo)]
        # Commodities get a second separator: the one used INSIDE the multi-value
        # "Used To Craft" element, independent of the element separator above.
        self.usage_sep_combo = None
        self.usage_max_combo = None
        if category == "commodities":
            self.usage_sep_combo = self._picker("usage_separator", SEPARATORS)
            pickers.append(("enhancements.tag_craft_usage_separator_label", self.usage_sep_combo))
            # How many craft-usage codes the name tag lists before "+N"
            # (#661): a long tag pushes the tractor beam's crate quality off
            # its one line in game. 0 = All.
            self.usage_max_combo = self._picker(
                "usage_max_codes", [(n, self._usage_max_text(n)) for n in USAGE_MAX_CODES_CHOICES])
            pickers.append(("enhancements.tag_usage_max_codes_label", self.usage_max_combo))
        _same_width(*(combo for _key, combo in pickers), least=PICKER_WIDTH)
        choices = Rows(self._ROW_H)
        for key, combo in pickers:
            choices.add(self._label(key), combo, keep_small=True)
        label, self.preview = self._preview_line()
        choices.add(label, self.preview, keep_small=True)
        self.crate = self.crate_warning = None
        if category == "commodities":
            # The same tag on a crate of the mineral with the longest name, which
            # the game cuts off at a fixed width: a long tag takes the average
            # quality behind it with it.
            self.crate, self.crate_warning = CrateLine(), Caution(NOTE_WIDTH)
            choices.add(self._label("enhancements.crate_preview_label"), self.crate,
                        keep_small=True)
            self._put(self.crate_warning.warn, "enhancements.crate_quality_hidden")
            choices.add(QLabel(), self.crate_warning)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(Beside(elements, choices, gap=TAG_GAP, share=0))
        column.addStretch()
        self.config_changed.connect(self._show_preview)
        self._show_preview()

    def _show_preview(self) -> None:
        name = tagged_name(self.category, self.config)
        if not tag_of(self.category, self.config):
            name += "   " + dim(_aside("enhancements.tag_preview_no_tag"))
        self.preview.show_line(name)
        if self.crate is not None:
            label = crate_label(self.config)
            self.crate.show_line(label.markup)
            self.crate_warning.setVisible(not label.quality_shows)

    # ── Row population + reorder ─────────────────────────────────────────

    def _repopulate_list(self) -> None:
        """Rebuild the row widgets from ``self.config.elements`` in order."""
        for row in self._rows:
            self._rows_column.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

        for idx, spec in enumerate(self.config.elements):
            row_widget = _ElementRow(spec, mapping=self.config.class_mapping)
            row_widget.setFixedHeight(self._ROW_H)
            row_widget.changed.connect(self.config_changed)
            row_widget.edit_mapping_requested.connect(
                lambda k=spec.kind: self._open_mapping_dialog(k)
            )
            row_widget.move_up.connect(lambda i=idx: self._move_row(i, -1))
            row_widget.move_down.connect(lambda i=idx: self._move_row(i, +1))
            self._rows_column.insertWidget(idx, row_widget)
            self._rows.append(row_widget)

        # Disable the up-arrow on the first row and down-arrow on the
        # last, so users can't move rows off the ends.
        for i, r in enumerate(self._rows):
            r.set_move_enabled(can_up=(i > 0), can_down=(i < len(self._rows) - 1))

        # Equalize the names' and the styles' widths across all rows so
        # columns line up visually, on the other kinds' pages too.
        name, style = _element_widths()
        _same_width(*(r.enable_cb for r in self._rows), least=name)
        _same_width(*(r.style_combo for r in self._rows), least=style)

    def _move_row(self, index: int, delta: int) -> None:
        """Swap ``self.config.elements[index]`` with its neighbor at
        ``index + delta`` (delta is -1 or +1) and rebuild the row list."""
        target = index + delta
        if target < 0 or target >= len(self.config.elements):
            return
        elems = self.config.elements
        elems[index], elems[target] = elems[target], elems[index]
        self._repopulate_list()
        self.config_changed.emit()

    # ── Mapping editor ───────────────────────────────────────────────────

    def _open_mapping_dialog(self, kind: str | None = None):
        """Open the variant-mapping editor for a specific element kind.

        Filters the shared class_mapping to only the keys belonging to
        *kind* so the user sees Class entries OR Type entries, not both.
        On accept, merges the edited subset back into the full mapping."""
        from src.utils.tag_builder import CATEGORY_ELEMENT_KINDS, DEFAULT_KIND_MAPPINGS
        kind_defaults = DEFAULT_KIND_MAPPINGS.get(kind, {})
        # Keys that belong to OTHER kinds *in this category* — exclude them from
        # this dialog. Scoped to the category (not all kinds globally) because
        # some keys collide across categories: component "type" and commodity
        # "usage" both map "Power Plant" / "Cooler" / "Quantum Drive" / "Radar"
        # with different codes, so a global exclusion would hide those rows when
        # editing commodity usage.
        category_kinds = set(CATEGORY_ELEMENT_KINDS.get(self.category, ()))
        other_keys = set()
        for other_kind in category_kinds:
            if other_kind != kind:
                other_keys.update(DEFAULT_KIND_MAPPINGS.get(other_kind, {}).keys())
        kind_mapping = {k: v for k, v in self.config.class_mapping.items() if k not in other_keys}

        kind_label = ELEMENT_LABELS.get(kind, kind or self.category)
        title = f"Edit {kind_label} variants"
        dialog = TagMappingDialog(
            kind_mapping, kind_defaults, title, parent=self,
        )
        if dialog.exec():
            result = dialog.result_mapping()
            for k in list(self.config.class_mapping):
                if k not in other_keys:
                    del self.config.class_mapping[k]
            self.config.class_mapping.update(result)
            self._repopulate_list()
            self.config_changed.emit()

    def _show_config(self) -> None:
        self._select(self.sep_combo, self.config.separator)
        self._select(self.enc_combo, self.config.enclosing)
        self._select(self.placement_combo, self.config.placement)
        if self.usage_sep_combo is not None:
            self._select(self.usage_sep_combo, self.config.usage_separator)
        if self.usage_max_combo is not None:
            self._select(self.usage_max_combo, self.config.usage_max_codes)
        self._repopulate_list()

    @staticmethod
    def _usage_max_text(n: int) -> str:
        return tr("enhancements.tag_usage_max_codes_all") if n == 0 else str(n)

    def retranslate_ui(self) -> None:
        """Re-apply tr() to every static widget on this page after a language
        switch. Element names and the text of the styles and dropdowns come
        from src.utils.tag_builder's option tables, which don't route through
        tr() (a separate, larger conversion)."""
        super().retranslate_ui()
        if self.usage_max_combo is not None:
            for i in range(self.usage_max_combo.count()):
                self.usage_max_combo.setItemText(
                    i, self._usage_max_text(self.usage_max_combo.itemData(i)))
        for row in self._rows:
            row.retranslate_ui()
        self._show_preview()


class _MissionTitlesPage(_TagPage):
    """What goes on a mission's title. The hauling ones get a route and shorter
    words: a TagConfig, as the other pages' is. The tags on any mission's are
    settings of their own, saved as they change."""

    # One of those tags was switched on or off.
    title_tag_changed = pyqtSignal(str)
    # The same for [BP Complete]. MainWindow weaves that tag in, as it does
    # [Owned], so nothing is generated for it
    # (blueprint_meta.MISSION_BLUEPRINT_DESCS_FILE says why).
    bp_complete_tag_changed = pyqtSignal()

    def __init__(self, config: TagConfig, parent: QWidget | None = None):
        super().__init__(MISSION_TITLES, config, parent)
        self._title_tag_checkboxes: dict[str, WrappingCheckBox] = {}
        self.hauling_box = self._build_hauling()
        tags = QWidget()
        tags.setLayout(Beside(self._build_general_tags(), self._build_scanning_tag(), share=.6))
        self.reset_btn = self._reset_button("enhancements.mt_reset_tooltip", self.reset_to_defaults)
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(8)
        # The longest line about a hauling setting goes on to a second one
        # before the tags have to go under them.
        lines.addLayout(Beside(self.hauling_box, tags, share=.65, slack=(120, 0)))
        lines.addWidget(self.reset_btn, 0, Qt.AlignmentFlag.AlignRight)
        self._show_title_tags()
        self._show_config()

    # ── Hauling missions ─────────────────────────────────────────────────

    def _build_hauling(self) -> TitledBox:
        """On the left the route and what it looks like, on the right the words
        of the title, and under both what they make of one."""
        self._mt_placement = self._picker("placement", MISSION_TITLE_PLACEMENTS)
        self._mt_arrow = self._picker("route_arrow", ROUTE_ARROWS)
        self._mt_sep = self._picker("title_separator", TITLE_SEPARATORS)
        self._mt_detail = self._picker("location_detail", LOCATION_DETAILS)
        self._mt_rank_sep = self._picker("rank_separator", RANK_SEPARATORS)
        # What shapes the route, which is greyed out without one.
        self._route_pickers = (self._mt_placement, self._mt_arrow, self._mt_sep, self._mt_detail)
        _same_width(*self._route_pickers, self._mt_rank_sep)
        route, words = Rows(), Rows()
        self._mt_enable = self._tick("enhancements.mt_enable_route_cb", self._on_mt_enable)
        route.add(self._mt_enable)
        self._route_labels = []
        for key, combo in zip(("enhancements.tag_placement_label",
                               "enhancements.mt_route_arrow_label",
                               "enhancements.mt_title_separator_label",
                               "enhancements.mt_location_detail_label"), self._route_pickers):
            self._route_labels.append(self._label(key, INSET))
            route.add(self._route_labels[-1], combo, keep_small=True)

        self._mt_standardize = self._add_tick(
            words, "enhancements.mt_standardize_cb",
            lambda on: self._set_field("standardize_hauling_names", on))
        self._mt_shorten_titles = self._add_tick(
            words, "enhancements.mt_shorten_titles_cb",
            lambda on: self._set_phrases(_SHORTEN_PHRASES, on))
        self._mt_shorten_sizes = self._add_tick(
            words, "enhancements.mt_shorten_sizes_cb",
            lambda on: self._set_field("shortened_sizes", _ALL_SIZE_WORDS if on else frozenset()))
        self._mt_abbrev_boxes: dict[str, QCheckBox] = {}
        self._mt_underline_direct = self._mt_abbrev_boxes["underline_direct"] = self._add_tick(
            words, "enhancements.mt_underline_direct_cb",
            lambda on: self._set_phrases(("underline_direct",), on))
        for key, label, *_rest in REMOVE_WORD_OPTIONS:
            box = self._mt_abbrev_boxes[key] = WrappingCheckBox(label, marks=False)
            box.toggled.connect(lambda on, k=key: self._set_phrases((k,), on))
        words.add(_side_by_side(*(self._mt_abbrev_boxes[key] for key, *_ in REMOVE_WORD_OPTIONS),
                                gap=INSET))
        words.add(self._label("enhancements.mt_rank_separator_label", INSET), self._mt_rank_sep,
                  keep_small=True)

        label, self.preview = self._preview_line(INSET)
        self._route_labels.append(label)
        _same_width(*self._route_labels)
        shown = _side_by_side(self._route_labels[-1], self.preview)
        shown.layout().setContentsMargins(0, 6, 0, 2)
        return self._box("enhancements.mt_hauling_group", "enhancements.mt_route_hint",
                         Beside(route, words, gap=30, line_gap=0, share=0, slack=(0, 260)), shown)

    def show_preview(self, title: str) -> None:
        """What the settings make of a hauling mission's title."""
        if not self._mt_enable.isChecked():
            title += "  " + dim(_aside("enhancements.mt_preview_route_off"))
        self.preview.show_line(title)

    def _tick(self, key: str, changed, marks: bool = False) -> WrappingCheckBox:
        box = WrappingCheckBox(marks=marks)
        self._put(box.setText, key)
        box.toggled.connect(changed)
        return box

    def _add_tick(self, rows: Rows, key: str, changed, marks: bool = False) -> WrappingCheckBox:
        """A line with a tick box, and beside it what its text says in brackets,
        which works as the box does."""
        box, about = self._tick(key, changed, marks), Words()

        def share_out(text: str) -> None:
            name, explanation = _parted(text)
            box.setText(name)
            about.setText(explanation)
            box.setAccessibleDescription(explanation)

        self._put(share_out, key)
        about.clicked.connect(box.click)
        rows.add(box, about)
        return box

    def _route(self):
        """The config's one element, which is the route's on/off switch."""
        return next((e for e in self.config.elements if e.kind == "route"), None)

    def _on_mt_enable(self, checked: bool) -> None:
        if self._route():
            self._route().enabled = checked
        self._sync_route_pickers()
        self.config_changed.emit()

    def _sync_route_pickers(self) -> None:
        """What shapes the route is greyed out without one. The rank separator
        is no part of it."""
        for picker in self._route_pickers:
            picker.setEnabled(self._mt_enable.isChecked())

    def _set_phrases(self, keys, on: bool) -> None:
        """Have *keys* among the words to shorten, take out or underline, or not."""
        phrases = self.config.abbreviated_phrases
        self._set_field("abbreviated_phrases",
                        phrases | frozenset(keys) if on else phrases - frozenset(keys))

    def _show_config(self) -> None:
        cfg, route = self.config, self._route()
        ticks = {self._mt_enable: bool(route and route.enabled),
                 self._mt_standardize: cfg.standardize_hauling_names,
                 self._mt_shorten_titles: _SHORTEN_PHRASES <= cfg.abbreviated_phrases,
                 self._mt_shorten_sizes: _ALL_SIZE_WORDS <= cfg.shortened_sizes}
        ticks.update((box, key in cfg.abbreviated_phrases)
                     for key, box in self._mt_abbrev_boxes.items())
        for box, on in ticks.items():
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self._select(self._mt_placement, cfg.placement)
        self._select(self._mt_arrow, cfg.route_arrow)
        self._select(self._mt_sep, cfg.title_separator)
        self._select(self._mt_rank_sep, cfg.rank_separator)
        self._select(self._mt_detail, cfg.location_detail)
        self._sync_route_pickers()

    # ── The tags ─────────────────────────────────────────────────────────

    def _build_general_tags(self) -> TitledBox:
        """Show/hide the [REP]/[BP]/[ACE] markers on the mission TITLE only:
        "General Tags" (2.2.0) on every mission type's, independent of the
        mission detail fields (the body) and of the hauling config."""
        rows = Rows()
        for tag, key in GENERAL_TAGS:
            self._title_tag_checkboxes[tag] = self._add_tick(
                rows, key, lambda on, t=tag: self._on_title_tag_toggled(t, on), marks=True)
        return self._box("enhancements.mt_general_tags_group", "enhancements.mt_general_tags_hint",
                         rows)

    def _build_scanning_tag(self) -> TitledBox:
        """The one tag of a single mission family, Recco Battaglia's
        Scan/Mining contracts (4.9+)."""
        (tag, key), rows = SCANNING_TAG, Rows()
        box = self._title_tag_checkboxes[tag] = self._tick(
            key, lambda on: self._on_title_tag_toggled(tag, on), marks=True)
        rows.add(box)
        return self._box("enhancements.mt_scanning_group", "enhancements.mt_scanning_hint", rows)

    def tag_boxes(self) -> dict:
        """The tick box of each tag a generation writes: not [BP Complete]'s,
        which is woven in on load."""
        return {tag: box for tag, box in self._title_tag_checkboxes.items()
                if tag != AppSettings.MISSION_TITLE_TAG_BP_COMPLETE}

    def _on_title_tag_toggled(self, tag: str, on: bool) -> None:
        AppSettings.set_mission_title_tag(tag, on)
        self.title_tag_changed.emit(tag)
        if tag == AppSettings.MISSION_TITLE_TAG_BP_COMPLETE:
            self.bp_complete_tag_changed.emit()

    def title_tags(self) -> dict[str, bool]:
        """Which of the tags are on."""
        return {tag: box.isChecked() for tag, box in self._title_tag_checkboxes.items()}

    def _show_title_tags(self) -> None:
        for tag, on in AppSettings.get_mission_title_tags().items():
            box = self._title_tag_checkboxes[tag]
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)

    # ── Reset, import and language ───────────────────────────────────────

    def reset_to_defaults(self) -> None:
        # The tags aren't staged until the next generation like the rest of
        # the page, so a reset saves them too.
        for tag in self._title_tag_checkboxes:
            AppSettings.set_mission_title_tag(tag, AppSettings.get_mission_title_tag_default(tag))
        super().reset_to_defaults()

    def apply_config(self, cfg: TagConfig) -> None:
        """Adopt *cfg*, and show the tags as they are saved."""
        bp_complete = self._title_tag_checkboxes[AppSettings.MISSION_TITLE_TAG_BP_COMPLETE]
        was = bp_complete.isChecked()
        self._show_title_tags()
        super().apply_config(cfg)
        # It needs a re-weave, not a generation.
        if bp_complete.isChecked() != was:
            self.bp_complete_tag_changed.emit()

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        _same_width(*self._route_labels)
