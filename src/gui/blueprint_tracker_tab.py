"""Blueprint Tracker tab (#157; split into its own tab in 2.2.x, #222).

Two lists side by side: the blueprints in missions' POTENTIAL BLUEPRINTS
rewards that the player does not own, and the ones they do, with arrow
buttons to move picked rows between them. Owned items get an ``[Owned]`` tag
wherever they show up in a mission's potential blueprint rewards. Over the
lists are a card (how far along the player is, the last log scan, whether
the tags are in the game, Apply Owned Tags and the scan itself) and one row
of filters; a first start shows what to do first instead (4.0.1). Originally
a section at
the bottom of the Enhancements tab; moved to its own tab (still hosting most
of its i18n strings under the ``enhancements.blueprints_*`` namespace —
unchanged on purpose, since only the tab housing it changed, not the
strings' meaning).

The available universe is fed in by MainWindow via ``set_blueprint_items``
(it is computed from the loaded mission strings, which this tab can't see).
"""
from PyQt6.QtCore import QDateTime, QEvent, QLocale, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QStyle, QVBoxLayout, QWidget,
)

from src.gui.blueprint_tracker_widgets import (
    BlueprintList, BlueprintRow, ProgressCard, ProgressRing, SeenCheckBox, StartStep,
    UnlistedDialog, WideButton, search_icon,
)
from src.gui.combo_box import reposition_combo_popup_below_if_it_fits
from src.gui.tab_pieces import (
    WARNING_COLOR, RowPicker, edge_color, shade, style_card_button, style_field, wrapped_tip,
)
from src.gui.theme import get_button_color, host_in_scroll_area
from src.utils.blueprint_meta import (
    FACET_ATTRS,
    FACET_LABEL_KEYS,
    MISSION_LABEL_KEY,
    BlueprintItem,
    facet_sort_key,
    filter_choices,
    has_mission_list,
    mission_display_name,
    owned_progress,
    passes_filters,
    unlisted_owned,
)
from src.utils.i18n import tr
from src.utils.settings import AppSettings


class _NoWheelComboBox(RowPicker):
    """A combo box that never responds to mouse wheel scroll, focused or not,
    with the gap before its text every drop-down has (``RowPicker``, itself a
    NoScrollComboBox).

    NoScrollComboBox (#197) only ignores the wheel while unfocused, so a
    focused wheel scroll still changes its value — intentional there, but
    wrong for a pure filter dropdown: click Mission/Type/Class/Size/Grade
    once to pick a value, it keeps focus, and later scrolling the page while
    the mouse happens to be over it silently changes the filter instead of
    scrolling (#224). Always ignoring the wheel avoids that trap; still
    inherits NoScrollComboBox's popup-placement fix.
    """

    _MAX_VISIBLE_ITEMS = 12

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Mission enumerates one entry per unique mission title in the
        # loaded strings -- easily 100+. setMaxVisibleItems is the
        # documented Qt knob for this, but confirmed live (#388 follow-up)
        # it has no effect here on its own -- the popup still rendered
        # every row uncapped. Kept anyway (harmless, correct intent, some
        # Qt code paths still consult it for sizeHint); showPopup below
        # does the actual capping by force.
        self.setMaxVisibleItems(self._MAX_VISIBLE_ITEMS)

    def wheelEvent(self, event):  # noqa: N802 (Qt override)
        event.ignore()

    def showPopup(self):  # noqa: N802 (Qt override)
        # #388 follow-up: force the popup window's pixel height down to
        # _MAX_VISIBLE_ITEMS rows, computed from the view's own row height
        # so it holds regardless of font/theme, and force a real scrollbar
        # (see the policy line below -- Fusion's combo popup defaults to
        # tiny scroll-arrow buttons instead, confirmed live).
        super().showPopup()  # NoScrollComboBox: shows, positions below if it fits
        view = self.view()
        popup = view.window()
        # Fusion's combo popup prefers small top/bottom scroll-arrow
        # buttons over a real scrollbar once content overflows the
        # popup -- confirmed live (#388 follow-up), capping the height
        # above left no visible scrollbar at all. Forcing the policy on
        # makes Qt render the view's actual scrollbar instead.
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        row_height = view.sizeHintForRow(0) if self.count() else 0
        if row_height <= 0:
            row_height = view.fontMetrics().height() + 6
        capped_height = row_height * self._MAX_VISIBLE_ITEMS + 2 * view.frameWidth() + 4
        if popup.height() > capped_height:
            popup.setFixedHeight(int(capped_height))
            # NoScrollComboBox's own "does it fit below" check (inside the
            # super().showPopup() call above) ran against the OLD, uncapped
            # height -- a 100+ row list rarely fits below, so it likely left
            # the popup flipped above the combo instead. Re-run the same check
            # now that the popup is a fraction of that size.
            reposition_combo_popup_below_if_it_fits(self, popup)
        # Qt makes the list as wide as its longest row and moves it left where
        # the screen ends, which the line above takes back. The filters share
        # one row now (4.0.1), so a mission's name can reach that far.
        area = self.screen().availableGeometry()
        popup.move(max(area.left(), min(popup.x(), area.right() + 1 - popup.width())), popup.y())


def _relabel_details_button(box: QMessageBox, shown_label: str, hidden_label: str) -> None:
    """Rename a QMessageBox's auto-added "Show Details.../Hide Details..."
    button to *shown_label* while collapsed and *hidden_label* while
    expanded.

    setDetailedText() gives every such button the generic Qt-default label,
    which doesn't say what the details actually are (#234 follow-up: a user
    had to click through to discover "Show Details..." meant the skipped-
    blueprint list). Qt has no direct API to set that text at creation time,
    so this finds it by its ActionRole (the role Qt assigns the details
    toggle specifically, distinct from OK/Yes/No) and relabels it after the
    box is otherwise fully configured.

    QMessageBox computes its layout size around the *original* "Show
    Details..." button before this runs, so a longer replacement label
    (confirmed live: "Show Added Blueprints" got clipped to "...w Added
    Blueprints") doesn't widen the dialog on its own. Relying purely on
    layout re-invalidation is timing-sensitive (QMessageBox isn't fully
    laid out until it's actually shown), so this also sets an explicit
    minimum width on the button itself from its own font metrics, sized for
    the longer of the two labels -- a deterministic floor that doesn't
    depend on when Qt gets around to recomputing the rest of the layout.
    Needed for every language here, not just English: several translations
    (e.g. German "Übersprungene Baupläne anzeigen") run longer still.

    Also confirmed live: Qt resets this button's text to its own "Show
    Details.../Hide Details..." on every click (it's the same button
    toggling between expanded/collapsed, and Qt's internal handler rewrites
    the label each time), so a one-time setText() here gets clobbered the
    moment the user clicks it -- and re-applying it synchronously on
    `toggled` still lost the race (confirmed live: label reverted anyway),
    meaning Qt's own reset runs after ours within the same click, not
    before. QTimer.singleShot(0, ...) defers the re-apply to the next
    event-loop iteration, strictly after all of the click's synchronous
    handling (Qt's included) has finished, so it always has the last word
    regardless of internal ordering.

    A first pass picked between the two labels via `btn.isChecked()`, which
    left the button stuck on the shown label forever (confirmed live) --
    Qt's details button is a plain QPushButton, not checkable, so
    isChecked() always returns False no matter how many times it's clicked.
    Tracking the expanded/collapsed state ourselves (a plain bool flipped
    once per click, independent of any Qt button state) fixes that, since
    each click here corresponds 1:1 with Qt's own internal visibility
    toggle.
    """
    for btn in box.buttons():
        if box.buttonRole(btn) == QMessageBox.ButtonRole.ActionRole:
            fm = btn.fontMetrics()
            needed_width = max(
                fm.horizontalAdvance(shown_label), fm.horizontalAdvance(hidden_label)
            ) + 24
            btn.setMinimumWidth(needed_width)

            state = {"expanded": False}

            def _apply_label(btn=btn, state=state, shown_label=shown_label, hidden_label=hidden_label):
                btn.setText(hidden_label if state["expanded"] else shown_label)

            def _on_clicked(_checked=False, state=state, cb=_apply_label):
                state["expanded"] = not state["expanded"]
                QTimer.singleShot(0, cb)

            btn.clicked.connect(_on_clicked)
            _apply_label()
            layout = box.layout()
            if layout is not None:
                layout.invalidate()
                layout.activate()
            box.adjustSize()


def _with_text_color(sheet: str, color: str) -> str:
    """A button's style sheet with its text in *color*. The card's plain style
    can be a list of declarations or a QPushButton rule, and Qt ignores a
    declaration added after a rule, so the color goes in a rule of its own,
    with a list of declarations made a rule first."""
    if "{" not in sheet:
        sheet = f"QPushButton {{ {sheet} }}"
    return f"{sheet} QPushButton {{ color: {color}; }}"


class BlueprintTrackerTab(QWidget):
    """Track owned blueprints against mission POTENTIAL BLUEPRINTS rewards."""

    # The owned-blueprint set changed. MainWindow re-weaves [Owned] tags into
    # the strings table and refreshes it.
    owned_items_changed = pyqtSignal()
    # The user clicked "Scan Logs for Owned Blueprints". MainWindow owns the
    # worker/progress-dialog lifecycle (the threading model every other
    # file-scan action in this app follows) and calls back into
    # AppSettings.set_owned_items() + _recompute_owned() on completion,
    # which re-renders this tab the same way any other Owned change does.
    scan_logs_requested = pyqtSignal()
    # The user clicked "Apply Owned Tags". MainWindow re-weaves the [Owned]
    # tag into the loaded strings' blueprint-list bullets so the current
    # Owned set is reflected on demand, without needing to move an item
    # between the two lists first.
    apply_owned_requested = pyqtSignal()
    # The user clicked Generate Enhancements, shown here while there is no
    # blueprint list (4.0.1). MainWindow runs it as the Enhancements tab's own.
    generate_requested = pyqtSignal()

    # The widest the first start's steps get, and each filter's share of the
    # room its row has left.
    _STEPS_WIDTH = 980
    # The least width of the card's two buttons, Apply Owned Tags and the scan.
    _CARD_BUTTON_WIDTH = 270
    _FILTER_SHARES = {"type": 2, "mission": 4, "cls": 2, "size": 1, "grade": 1}

    def __init__(self):
        super().__init__()
        # name -> BlueprintItem, set by MainWindow.
        # Owned state itself lives in AppSettings (single source of truth).
        self._blueprint_meta: dict = {}
        # #372: every real item name this install knows about, wider than
        # _blueprint_meta's keys -- see set_known_item_names.
        self._known_item_names: set = set()
        # How each item's name is written now, tag included, with the name.
        self._item_names_written: dict = {}
        # Whether a name that is not among them is one no item has.
        self._can_tell_unknown = False
        # #569: renames imported names saved in another language, see
        # set_name_renamer. None leaves them as they are.
        self._rename_names = None
        # Whether the game has the [Owned] tags of the Owned set as it is now.
        # None: nothing to say, see set_tags_in_game.
        self._tags_in_game = None
        # Why Generate Enhancements is greyed out (#483), "" when it is not.
        self._generate_lock_reason = ""
        # Gates the Apply Owned Tags button, same pattern as the
        # Enhancements tab's Generate Enhancements / Save Tag Changes:
        # disabled until the Owned set changes since the last apply.
        self._owned_dirty = False
        self.setup_ui()

    # ── Building ──────────────────────────────────────────────────────────────

    def setup_ui(self):
        """The first start's page over the card, the filters, the lists and
        the row under them: ``_render_blueprint_lists`` shows what is needed."""
        self._content = QWidget()
        self._page = QVBoxLayout(self._content)
        self._page.setContentsMargins(16, 12, 16, 10)
        self._page.setSpacing(10)
        self._build_first_start()

        self._lists_page = QWidget()
        rows = QVBoxLayout(self._lists_page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(10)
        rows.addWidget(self._build_card())
        rows.addLayout(self._build_filters())
        rows.addLayout(self._build_lists(), 1)
        rows.addLayout(self._build_bottom_row())
        self._page.addWidget(self._lists_page, 1)
        self._page.addStretch()

        self._scan_buttons = (self._scan_logs_btn, self._scan_step.button)
        self._import_buttons = (self._import_owned_btn, self._import_step.button)
        for button in self._scan_buttons:
            button.clicked.connect(self.scan_logs_requested.emit)
        for button in self._import_buttons:
            button.clicked.connect(self._import_owned_blueprints)

        self.retranslate_ui()
        self.refresh_styles()
        self._content.installEventFilter(self)
        host_in_scroll_area(self, self._content)

    def _build_first_start(self) -> None:
        """What the tab is for and what to do first, from the texts the tab
        always had. Generate Enhancements also shows over the lists while
        there are owned blueprints but no list to find them in."""
        self._title_label = QLabel()
        self._title_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        self._page.addWidget(self._title_label)

        self._blueprints_desc_label = QLabel()
        self._blueprints_desc_label.setProperty("role", "secondary")
        self._blueprints_desc_label.setStyleSheet("font-size: 11px;")
        self._blueprints_desc_label.setWordWrap(True)
        self._blueprints_desc_label.setContentsMargins(0, 0, 0, 14)
        self._page.addWidget(self._blueprints_desc_label)

        self._generate_step = StartStep("1", lit=True)
        self._generate_step.button.clicked.connect(self.generate_requested.emit)
        self._scan_step, self._import_step = StartStep("2"), StartStep("")
        self._steps = QWidget()
        self._steps.setMaximumWidth(self._STEPS_WIDTH)
        steps = QVBoxLayout(self._steps)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(14)
        for step in (self._generate_step, self._scan_step, self._import_step):
            steps.addWidget(step)
        middle = QHBoxLayout()
        middle.addStretch(1)
        middle.addWidget(self._steps, 100)
        middle.addStretch(1)
        self._page.addLayout(middle)

    def _build_card(self) -> ProgressCard:
        """How far along the player is, when the logs were last scanned and
        whether the tags are in the game, with the scan and its tick boxes."""
        self._card = ProgressCard()
        self._summary_label = QLabel()
        self._summary_label.setStyleSheet("font-weight: bold; font-size: 16px;")
        self._last_scan_label, self._tags_label, self._unlisted_label = QLabel(), QLabel(), QLabel()
        self._unlisted_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self._unlisted_label.linkActivated.connect(lambda _link: self._show_unlisted())
        self._card.words.addStretch()
        self._card.words.addWidget(self._summary_label)
        for label in (self._last_scan_label, self._tags_label, self._unlisted_label):
            label.setProperty("role", "secondary")
            label.setStyleSheet("font-size: 12px;")
            label.setWordWrap(True)
            label.setMinimumWidth(150)
            self._card.words.addWidget(label)
        self._card.words.addStretch()

        self._scan_logs_btn = WideButton(self._CARD_BUTTON_WIDTH)
        # Beside the scan and as wide as it, as the two were before 4.0.1. Lit
        # red while the Owned set has changed since the last apply.
        self._apply_owned_btn = WideButton(self._CARD_BUTTON_WIDTH)
        self._apply_owned_btn.clicked.connect(self._on_apply_owned_clicked)

        # #308: force a full rescan back to the scanner's epoch floor,
        # ignoring the saved watermark -- for the rare case a user's owned
        # set drifted (e.g. an accidental unown) and a normal incremental
        # scan won't recover the missing blueprint. One-shot: MainWindow
        # unchecks it once the scan queue finishes, so it doesn't silently
        # keep forcing a full rescan (and the extra time that takes) on
        # every future click. Deliberately not persisted to AppSettings --
        # this isn't a standing preference.
        self._force_rescan_checkbox = SeenCheckBox()

        # #386: run "Scan Logs for Owned Blueprints" automatically on every
        # launch instead of only on a manual click. Off by default -- opt-in,
        # since it's an extra background log read on every startup. Reads
        # MainWindow's own scan pipeline (channel queue, watermark, #268
        # multi-channel coverage) unchanged; only the result feedback differs
        # (status bar, not a popup, so it doesn't interrupt every launch).
        self._auto_scan_startup_checkbox = SeenCheckBox()
        self._auto_scan_startup_checkbox.setChecked(
            AppSettings.get_auto_scan_blueprints_enabled()
        )
        self._auto_scan_startup_checkbox.toggled.connect(
            self._on_auto_scan_startup_toggled
        )

        # #386 follow-up: opt back INTO the manual scan's own popup for the
        # auto-scan too, for anyone who wants the interruption. Off by
        # default, same as the auto-scan checkbox itself -- the status bar
        # message stays the default so a launch that finds something new
        # doesn't surprise everyone who didn't ask for a popup. Only affects
        # the "found new blueprints" case; a quiet run still never pops
        # anything, checkbox or not.
        self._auto_scan_popup_checkbox = SeenCheckBox()
        self._auto_scan_popup_checkbox.setChecked(
            AppSettings.get_auto_scan_show_popup_enabled()
        )
        self._auto_scan_popup_checkbox.toggled.connect(
            AppSettings.set_auto_scan_show_popup_enabled
        )
        # #386 review: this setting has no effect unless auto-scan itself is
        # on -- greyed out (not just documented in the tooltip) so that's
        # visible rather than a silently inert checkbox.
        self._auto_scan_popup_checkbox.setEnabled(
            self._auto_scan_startup_checkbox.isChecked()
        )

        # Right under the button all three are about: a tooltip says so.
        self._scan_ticks = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._scan_ticks.addStretch()
        self._tick_boxes = (self._force_rescan_checkbox, self._auto_scan_startup_checkbox,
                            self._auto_scan_popup_checkbox)
        for box in self._tick_boxes:
            self._scan_ticks.addWidget(box)
        # Apply Owned Tags on the scan's left, so the tick boxes stay right
        # under the button all three are about. _arrange puts it over the
        # scan where there is no room for the two side by side.
        self._card_buttons = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._card_buttons.setSpacing(8)
        self._card_buttons.addStretch()
        for button in (self._apply_owned_btn, self._scan_logs_btn):
            # At their own width on the right, under each other too.
            self._card_buttons.addWidget(button, 0, Qt.AlignmentFlag.AlignRight)
        scan = QVBoxLayout()
        scan.setSpacing(5)
        scan.addLayout(self._card_buttons)
        scan.addLayout(self._scan_ticks)
        self._card.buttons.addLayout(scan)
        return self._card

    def _build_filters(self) -> QBoxLayout:
        """Every filter in one row, in two halves: ``_arrange`` puts the second
        under the first where there is no room for both. Each drop-down's first
        row is "Any" (data None), the rest come from the loaded metadata."""
        self._blueprints_search = QLineEdit()
        self._blueprints_search.setMinimumWidth(220)    # its hint in Russian, the longest
        self._blueprints_search.setClearButtonEnabled(True)
        self._blueprints_search.textChanged.connect(self._refilter_blueprint_lists)
        self._search_icon = self._blueprints_search.addAction(
            QIcon(), QLineEdit.ActionPosition.LeadingPosition)

        self._blueprints_mission_combo = self._build_picker()
        # A mission's name can take 350 px, so this one is not as wide as its
        # longest row, as the others are. The open list shows it in full.
        self._blueprints_mission_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._blueprints_mission_combo.setMinimumContentsLength(14)
        self._blueprints_facet_combos = {attr: self._build_picker() for attr in FACET_ATTRS}
        self._filter_labels = {}                # label -> the key of its text
        self._filters = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._filter_halves = []
        for names in (("type", "mission"), ("cls", "size", "grade")):
            half = QWidget()
            row = QHBoxLayout(half)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            if not self._filter_halves:
                row.addWidget(self._blueprints_search, 4)
            for name in names:
                label = QLabel()
                label.setProperty("role", "secondary")
                self._filter_labels[label] = FACET_LABEL_KEYS.get(name, MISSION_LABEL_KEY)
                combo = self._blueprints_facet_combos.get(name, self._blueprints_mission_combo)
                label.setBuddy(combo)           # its name for a screen reader
                row.addWidget(label)
                row.addWidget(combo, self._FILTER_SHARES[name])
            self._filters.addWidget(half, sum(row.stretch(i) for i in range(row.count())))
            self._filter_halves.append(half)
        return self._filters

    def _build_picker(self) -> _NoWheelComboBox:
        combo = _NoWheelComboBox()
        combo.currentIndexChanged.connect(self._refilter_blueprint_lists)
        return combo

    def _build_lists(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        self._available_box, self._blueprints_available_list = self._build_list(
            self._own_selected_blueprints)
        row.addWidget(self._available_box, 1)

        arrows = QVBoxLayout()
        arrows.setSpacing(12)
        arrows.addStretch()
        self._blueprints_add_btn, self._blueprints_remove_btn = WideButton(112), WideButton(112)
        self._blueprints_add_btn.clicked.connect(self._own_selected_blueprints)
        self._blueprints_remove_btn.clicked.connect(self._unown_selected_blueprints)
        for button in (self._blueprints_add_btn, self._blueprints_remove_btn):
            button.setMinimumHeight(34)
            arrows.addWidget(button)
        arrows.addStretch()
        row.addLayout(arrows)

        self._owned_box, self._blueprints_owned_list = self._build_list(
            self._unown_selected_blueprints)
        row.addWidget(self._owned_box, 1)
        return row

    def _build_list(self, move) -> "tuple[QGroupBox, BlueprintList]":
        """A titled list whose rows *move* to the other one on a double click."""
        box, lst = QGroupBox(), BlueprintList()
        inside = QVBoxLayout(box)
        inside.setContentsMargins(10, 8, 10, 8)
        inside.addWidget(lst)
        lst.itemDoubleClicked.connect(lambda *_: move())
        lst.itemSelectionChanged.connect(self._refresh_arrows)
        return box, lst

    def _build_bottom_row(self) -> QHBoxLayout:
        # Display-only toggle (#221): show each item's Tag Builder tag inline
        # instead of the bare name. Matching/filtering/Owned tracking always
        # use the bare name regardless — see BlueprintItem.tagged_name.
        self._blueprints_show_tags = SeenCheckBox()
        self._blueprints_show_tags.setChecked(AppSettings.get_blueprint_show_tags())
        self._blueprints_show_tags.toggled.connect(self._on_blueprints_show_tags_toggled)
        self._export_owned_btn, self._import_owned_btn = QPushButton(), QPushButton()
        self._export_owned_btn.clicked.connect(self._export_owned_blueprints)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self._blueprints_show_tags)
        row.addStretch()
        for button in (self._export_owned_btn, self._import_owned_btn):
            button.setStyleSheet("padding: 4px 16px;")
            row.addWidget(button)
        return row

    # ── Fitting the window ────────────────────────────────────────────────────

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._arrange()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        # What a part needs is known only once it has shown with its own font,
        # after the first resize, and changes with its text.
        if watched is self._content and event.type() == QEvent.Type.LayoutRequest:
            self._arrange()
        return super().eventFilter(watched, event)

    def _arrange(self) -> None:
        """The filters in one row, Apply Owned Tags beside the scan and the
        scan's tick boxes beside each other, while there is room for what they
        need. Else the second half of the filters goes under the first, Apply
        Owned Tags over the scan and the tick boxes under each other."""
        margins, inside = self._page.contentsMargins(), self._card.layout().contentsMargins()
        # As if the scroll bar showed, so that it coming or going changes
        # nothing here (which could make it come and go without end).
        room = (self.width() - margins.left() - margins.right()
                - self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))
        # Beside the tick boxes are the ring and the words, each on one line:
        # the longer of the two about the tags too, so that moving a blueprint
        # never shifts the boxes.
        words = max(label.fontMetrics().horizontalAdvance(text) for label, text in (
            (self._summary_label, self._summary_label.text()),
            (self._last_scan_label, self._last_scan_label.text()),
            *((self._tags_label, self._tags_text(there)) for there in (True, False))))
        beside = (inside.left() + inside.right() + ProgressRing.SIZE + words
                  + 2 * self._card.layout().spacing())
        for row, gap, taken, parts in (
                (self._filters, 8, 0, [h.minimumSizeHint() for h in self._filter_halves]),
                (self._card_buttons, 8, beside, [button.sizeHint() for button in (
                    self._apply_owned_btn, self._scan_logs_btn)]),
                (self._scan_ticks, 14, beside, [box.sizeHint() for box in self._tick_boxes])):
            fits = taken + sum(part.width() for part in parts) + gap * (len(parts) - 1) <= room
            row.setDirection(QBoxLayout.Direction.LeftToRight if fits
                             else QBoxLayout.Direction.TopToBottom)
            spacing = gap if fits else 4
            # Only a change: Qt lays the page out again after every setSpacing,
            # which brings it back here, without end.
            if row.spacing() != spacing:
                row.setSpacing(spacing)

    def refresh_styles(self) -> None:
        """Re-apply the theme's colors (MainWindow calls this after a live
        theme swap, with its toolbar buttons)."""
        self._card.refresh_styles()
        for step in (self._generate_step, self._scan_step, self._import_step):
            step.refresh_styles()
        style_card_button(self._scan_logs_btn, lit=True)
        self._set_owned_btn_dirty(self._owned_dirty)  # the theme's own red
        self._pair_card_buttons()
        style_field(self._blueprints_search)
        self._search_icon.setIcon(search_icon(edge_color(QApplication.palette(), .6)))
        self._show_tags_line()
        self._show_unlisted_line()

    def _pair_card_buttons(self) -> None:
        """Apply Owned Tags and the scan as wide as each other, as the old page
        had them: each as wide as the longer of the two texts needs, and never
        less than _CARD_BUTTON_WIDTH. Again after each change of text or style."""
        pair = (self._apply_owned_btn, self._scan_logs_btn)
        width = max(self._CARD_BUTTON_WIDTH, *(button.text_width() for button in pair))
        for button in pair:
            button.set_least(width)

    # ── Texts ─────────────────────────────────────────────────────────────────

    def retranslate_ui(self) -> None:
        """Set every text on the tab: as it is built, and again after a
        language switch."""
        self._title_label.setText(tr("blueprint_tracker.title"))
        self._blueprints_desc_label.setText(tr("enhancements.blueprints_desc"))
        self._generate_step.about.setText(tr("enhancements.blueprints_empty_note"))
        self._generate_step.button.setText(tr("enhancements.generate_btn"))
        # Its second line says which channels a scan reads.
        self._scan_step.about.setText(tr("blueprint_tracker.scan_logs_tooltip").split("\n")[0])
        self._import_step.about.setText(tr("blueprint_tracker.import_owned_tooltip"))
        for button in self._scan_buttons:
            button.setText(tr("blueprint_tracker.scan_logs_btn"))
        for widgets, text, tip in (
                (self._import_buttons, "blueprint_tracker.import_owned_btn",
                 "blueprint_tracker.import_owned_tooltip"),
                ([self._export_owned_btn], "blueprint_tracker.export_owned_btn",
                 "blueprint_tracker.export_owned_tooltip"),
                ([self._force_rescan_checkbox], "blueprint_tracker.force_rescan_checkbox",
                 "blueprint_tracker.force_rescan_tooltip"),
                ([self._auto_scan_startup_checkbox], "blueprint_tracker.auto_scan_startup_checkbox",
                 "blueprint_tracker.auto_scan_startup_tooltip"),
                ([self._auto_scan_popup_checkbox], "blueprint_tracker.auto_scan_popup_checkbox",
                 "blueprint_tracker.auto_scan_popup_tooltip"),
                ([self._blueprints_add_btn], "blueprint_tracker.to_owned_btn",
                 "enhancements.blueprints_add_tooltip"),
                ([self._blueprints_remove_btn], "blueprint_tracker.to_available_btn",
                 "enhancements.blueprints_remove_tooltip")):
            for widget in widgets:
                widget.setText(tr(text))
                widget.setToolTip(wrapped_tip(tr(tip)))
        # #386 review: the scan button's tooltip follows its own enabled state
        # rather than a second tracked flag -- correct even if a scan happens
        # to be running when the language switches.
        self.set_scan_logs_enabled(self._scan_logs_btn.isEnabled())
        self._apply_owned_btn.setText(tr("blueprint_tracker.apply_owned_tag_btn"))
        self._set_owned_btn_dirty(self._owned_dirty)  # re-applies the right tooltip
        self._pair_card_buttons()
        self.set_generate_locked(self._generate_lock_reason)
        self._blueprints_show_tags.setText(tr("enhancements.blueprints_show_tags_checkbox"))
        self._blueprints_search.setPlaceholderText(tr("enhancements.blueprints_search_placeholder"))
        self._blueprints_search.setAccessibleName(self._blueprints_search.placeholderText())

        # What Type, Class, Size and Grade are for, where the pointer asks.
        note = wrapped_tip(tr("enhancements.blueprints_filter_note"))
        for label, key in self._filter_labels.items():
            label.setText(tr(key))
            label.setToolTip(note if key != MISSION_LABEL_KEY else "")
        for combo in self._blueprints_facet_combos.values():
            combo.setToolTip(note)
        # "Any" and the starters' mission are the app's own words, and a load
        # after the switch that brings the same list leaves the filters alone.
        self._populate_filter_combos()

        headings = [tr("enhancements.blueprints_group"), tr("blueprint_tracker.type_heading"),
                    tr("filters.category_missions")]
        for lst in (self._blueprints_available_list, self._blueprints_owned_list):
            lst.setHeaderLabels(headings)
        self.refresh_last_scan()
        self._show_tags_line()
        self._render_blueprint_lists(anew=True)

    def refresh_last_scan(self) -> None:
        """Say when the logs were last scanned and how many blueprints that
        added, in Windows' own short date and time. Nothing before the first."""
        when, added = AppSettings.get_blueprint_last_scan() or (None, 0)
        self._last_scan_label.setVisible(when is not None)
        self._last_scan_label.setText("" if when is None else tr(
            "blueprint_tracker.last_scan", count=added,
            when=QLocale.system().toString(QDateTime(when), QLocale.FormatType.ShortFormat)))

    def set_tags_in_game(self, there: "bool | None") -> None:
        """Say whether the [Owned] tags of the Owned set as it is now are in
        the game (MainWindow knows). None says nothing."""
        self._tags_in_game = there
        self._show_tags_line()

    @staticmethod
    def _tags_text(there: bool) -> str:
        return (tr("blueprint_tracker.tags_in_game") if there else
                tr("blueprint_tracker.tags_not_in_game", button=tr("toolbar.apply_btn")))

    def _show_tags_line(self) -> None:
        self._tags_label.setVisible(self._tags_in_game is not None)
        self._tags_label.setText(self._tags_text(self._tags_in_game is True))
        color = "" if self._tags_in_game else (
            f" color: {shade(WARNING_COLOR, QApplication.palette())};")
        self._tags_label.setStyleSheet(f"font-size: 12px;{color}")

    def _unlisted(self) -> "tuple[set, set]":
        """What the card does not count (``unlisted_owned``): nothing before
        the missions' lists are there, when it counts everything owned."""
        if not has_mission_list(self._blueprint_meta):
            return set(), set()
        return unlisted_owned(
            AppSettings.get_owned_items(), self._blueprint_meta,
            self._known_item_names if self._can_tell_unknown else ())

    def _show_unlisted_line(self) -> None:
        """How many owned blueprints the count leaves out, with a link to them.
        In the warning color while some have a name that no item has."""
        no_mission, unknown = self._unlisted()
        self._unlisted_label.setVisible(bool(no_mission or unknown))
        color = shade(WARNING_COLOR, QApplication.palette()) if unknown else ""
        self._unlisted_label.setStyleSheet(
            "font-size: 12px;" + (f" color: {color};" if color else ""))
        text = tr("blueprint_tracker.not_counted_unknown" if unknown
                  else "blueprint_tracker.not_counted",
                  count=len(no_mission) + len(unknown), unknown=len(unknown))
        link = tr("blueprint_tracker.not_counted_show")
        self._unlisted_label.setText(f'{text} <a href="#">{link}</a>')

    def _show_unlisted(self) -> None:
        """The box with the owned blueprints the count leaves out."""
        dialog = UnlistedDialog(self)
        dialog.setWindowTitle(tr("blueprint_tracker.not_counted_title"))
        dialog.no_mission.about.setText(tr("blueprint_tracker.no_mission_about"))
        dialog.unknown.about.setText(tr("blueprint_tracker.unknown_about"))
        dialog.remove.setText(tr("blueprint_tracker.unknown_remove_btn"))
        dialog.close_button.setText(tr("shader_cache.close_btn"))

        def fill() -> None:
            no_mission, unknown = self._unlisted()
            for part, key, names in (
                    (dialog.no_mission, "blueprint_tracker.no_mission_heading", no_mission),
                    (dialog.unknown, "blueprint_tracker.unknown_heading", unknown)):
                part.heading.setText(self._counted(key, len(names)))
            dialog.show_names(no_mission, unknown)
            if not (no_mission or unknown):
                dialog.accept()

        def remove(names) -> None:
            self._change_owned(names, set.difference_update)
            fill()

        dialog.remove_requested.connect(remove)
        fill()
        dialog.exec()
        dialog.deleteLater()

    # ── The lists ─────────────────────────────────────────────────────────────

    @staticmethod
    def _available_blueprints(all_names, owned) -> list:
        """Blueprint items not yet owned, sorted case-insensitively.

        Pure (Qt-free) so the available/owned split is unit-testable. Accepts a
        name iterable or a ``{name: meta}`` mapping (dict keys are the names).
        """
        return sorted(set(all_names) - set(owned), key=str.lower)

    def set_blueprint_items(self, meta) -> None:
        """Receive the blueprint-item metadata from MainWindow.

        *meta* is ``{name: BlueprintItem}``. Called after every load and every
        owned-set change, so the lists track the loaded strings.
        """
        changed = meta != self._blueprint_meta
        if changed:
            self._blueprint_meta = dict(meta)
            self._populate_filter_combos()
        self._render_blueprint_lists(anew=changed)

    def set_known_item_names(self, names, can_tell_unknown: bool = True, written=None) -> None:
        """Receive the wider "every real item this install knows about" set
        (#372) -- see ``blueprint_meta.known_item_names``. Deliberately not
        the same as ``self._blueprint_meta``'s keys: that's scoped to items
        currently eligible for the Owned star, which excludes anything CIG
        has rotated out of every mission's reward pool this patch. It tells
        Import Owned Blueprints which names are real items, decorated by a
        foreign editor or not (#372), and the card which owned names no item
        has (#766); the narrower ``_blueprint_meta`` set still governs what
        is listed as available and counted.

        *can_tell_unknown*: whether an owned name that is not among them is one
        no item has (``MainWindow._can_tell_unknown_names``), which the card
        then says. *written*: how each name is written now, for an imported
        list (``owned_items.normalize_item_name``).
        """
        self._item_names_written = dict(written or {})
        self._known_item_names = set(names or ())
        self._can_tell_unknown = can_tell_unknown

    def set_name_renamer(self, renamer) -> None:
        """Receive the callable Import Owned Blueprints renames its names
        with (#569): it takes a set of normalized names and returns ``(names,
        {old: new})``, each one renamed through its loc key to the name this
        tab lists for its item, or else to its name in the loaded strings
        (#638, ``MainWindow._rename_imported_names``). This tab cannot see
        the loaded strings or the other languages' files, so the window does
        the renaming, as a load does with the Owned set."""
        self._rename_names = renamer

    @staticmethod
    def _facet_sort_key(attr: str, value: str):
        """Sort facet values naturally, "Other" last (``blueprint_meta.facet_sort_key``)."""
        return facet_sort_key(attr, value)

    def _populate_filter_combos(self) -> None:
        """Refill the mission and facet combos with the values present in the
        metadata, preserving each current selection where it still exists."""
        missions, facets = filter_choices(self._blueprint_meta)
        self._refill_combo(self._blueprints_mission_combo, missions)
        for attr, combo in self._blueprints_facet_combos.items():
            self._refill_combo(combo, facets[attr])

    @staticmethod
    def _refill_combo(combo, values) -> None:
        """Rebuild *combo* as [Any, *values] preserving the prior selection."""
        prior = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(tr("enhancements.blueprints_facet_any"), None)
        for v in values:
            combo.addItem(mission_display_name(v), v)
        idx = combo.findData(prior)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _make_blueprint_item(self, name: str) -> BlueprintRow:
        """A list row: the name (or, with the "show tags" toggle on, the
        item's tagged item_Name value), what it is, and how many missions give
        it, or which one when there is only one. Its hover text holds all of
        them. The canonical name is the row's own (so filters/moves never
        depend on display text)."""
        meta = self._blueprint_meta.get(name) or BlueprintItem(name)
        shown = meta.tagged_name if AppSettings.get_blueprint_show_tags() else ""
        kind = ", ".join(filter(None, (
            meta.type, meta.cls,
            meta.size and tr("blueprint_tracker.size", size=meta.size),
            meta.grade and tr("blueprint_tracker.grade", grade=meta.grade))))
        missions = [mission_display_name(m) for m in sorted(meta.missions)]
        only = missions[0] if len(missions) == 1 else ""

        order = name.lower()
        # What says nothing comes last, after "Other", and a size sorts as a
        # number.
        keys = (order,
                (not meta.type, meta.type == "Other", meta.type or "", meta.cls or "",
                 (meta.size or "").zfill(3), meta.grade or "", order),
                (len(missions), only.lower(), order))

        bits = []
        attrs = " ".join(p for p in (meta.type, meta.cls, meta.size, meta.grade) if p)
        if attrs:
            bits.append(attrs)
        if missions:
            # One mission per line (#347). Comma-joined, a popular item
            # (the R97 Shotgun sits in ~37 mission bodies) rendered as a
            # single unreadable run of text; a player scanning for which
            # contract drops an item had to parse it word by word.
            #
            # The label comes from the translation with an empty
            # placeholder and is rstripped: every language's string is
            # "<Label>: {missions}", so this yields the label alone and
            # the list starts on the next line, without needing a second
            # translatable string for the header.
            label = tr("enhancements.blueprints_tooltip_missions",
                       missions="").rstrip()
            bits.append("\n".join([label, *(f"  • {m}" for m in missions)]))
        return BlueprintRow(
            name, [shown or name, kind, only or str(len(missions) or "")], keys, "\n".join(bits))

    def _render_blueprint_lists(self, anew: bool = False) -> None:
        """Show the metadata + the persisted owned set: only the rows that
        changed lists move, unless *anew* (the rows themselves would read
        differently). A tab with neither shows the first start instead."""
        owned = AppSettings.get_owned_items()
        for lst, names in (
            (self._blueprints_available_list, set(self._available_blueprints(
                self._blueprint_meta, owned))),
            (self._blueprints_owned_list, set(owned)),
        ):
            lst.show_names(names, self._make_blueprint_item, self._blueprint_item_visible, anew)
        self._show_counts()

        # Without the missions' lists there is no telling how many there are
        # to own.
        known = has_mission_list(self._blueprint_meta)
        counted, total = owned_progress(owned, self._blueprint_meta)
        self._card.ring.setVisible(known)
        self._card.ring.set_progress(counted, total)
        self._summary_label.setText(
            tr("sco.drawer_summary", owned=counted, total=total) if known
            else self._counted("enhancements.blueprints_owned_label", len(owned)))
        self._show_unlisted_line()

        first_start = not known and not owned
        for part in (self._title_label, self._blueprints_desc_label, self._scan_step,
                     self._import_step, self._generate_step.number):
            part.setVisible(first_start)
        self._steps.setVisible(not known)
        self._lists_page.setVisible(not first_start)

    def tour_target(self) -> QWidget:
        """What the guided tour points at here: the list to pick from, or what
        to do first while there is none."""
        return self._steps if self._lists_page.isHidden() else self._blueprints_available_list

    @staticmethod
    def _counted(key: str, count: int) -> str:
        """A list's heading with how many it holds."""
        return tr("blueprint_tracker.counted_heading", heading=tr(key), count=count)

    def _show_counts(self) -> None:
        """The headings with how many rows show, and the arrows to match."""
        for box, lst, key in (
            (self._available_box, self._blueprints_available_list,
             "enhancements.blueprints_available_label"),
            (self._owned_box, self._blueprints_owned_list,
             "enhancements.blueprints_owned_label"),
        ):
            box.setTitle(self._counted(key, len(lst.shown())))
        self._refresh_arrows()

    def _refresh_arrows(self) -> None:
        """An arrow is lit while there is something picked for it to move."""
        self._blueprints_add_btn.setEnabled(
            bool(self._blueprints_available_list.picked_names()))
        self._blueprints_remove_btn.setEnabled(
            bool(self._blueprints_owned_list.picked_names()))

    def _blueprint_item_visible(self, name: str) -> bool:
        """True if *name* passes the keyword, mission, and facet filters.

        An item with no value for a facet is hidden only when that facet is set
        to a specific value (not "Any") — so untyped items stay visible until a
        component facet is actually chosen.
        """
        kw = self._blueprints_search.text().strip().lower()
        if kw and kw not in name.lower():
            return False
        return passes_filters(
            self._blueprint_meta.get(name),
            self._blueprints_mission_combo.currentData(),
            {attr: combo.currentData()
             for attr, combo in self._blueprints_facet_combos.items()},
        )

    def _refilter_blueprint_lists(self, *_args) -> None:
        """Hide rows in both lists that don't pass the current filters (#374).

        Used to only touch the Available list -- the search box and Type/
        Class/Size/Grade/Mission dropdowns silently had no effect on the
        Owned list, so a player narrowing down to find one component among
        hundreds of owned items had no way to do it short of scrolling.
        _blueprint_item_visible is a pure predicate on the name alone, so
        applying it to both lists uniformly is correct: there's nothing
        list-specific about "does this item match the current filters".
        """
        for lst in (self._blueprints_available_list, self._blueprints_owned_list):
            lst.filter(self._blueprint_item_visible)
        self._show_counts()

    def _on_blueprints_show_tags_toggled(self, checked: bool) -> None:
        """Persist the show-tags display toggle and re-render (#221)."""
        AppSettings.set_blueprint_show_tags(checked)
        self._render_blueprint_lists(anew=True)

    def _on_auto_scan_startup_toggled(self, checked: bool) -> None:
        """Persist the auto-scan checkbox and keep the popup checkbox's
        enabled state in sync (#386 review) -- the popup setting has no
        effect unless auto-scan itself is on, so greying it out here
        (rather than leaving it clickable but inert) makes that visible."""
        AppSettings.set_auto_scan_blueprints_enabled(checked)
        self._auto_scan_popup_checkbox.setEnabled(checked)

    def _own_selected_blueprints(self) -> None:
        """Move every selected available item into the owned set (one write)."""
        self._move(self._blueprints_available_list, self._blueprints_owned_list, set.update)

    def _unown_selected_blueprints(self) -> None:
        """Move every selected owned item back to available (one write)."""
        self._move(self._blueprints_owned_list, self._blueprints_available_list,
                   set.difference_update)

    def _move(self, source: BlueprintList, target: BlueprintList, change) -> None:
        """Move what is picked in *source*, *change* being what that does to
        the owned set. The rows come up picked in *target*, so they are easy
        to find there and one click away from coming back."""
        names = source.picked_names()
        if not names:
            return
        self._change_owned(names, change)
        target.pick(names)
        source.setFocus()               # the arrow that had it is greyed out now

    def _change_owned(self, names, change) -> None:
        """Save the owned set with *change* done to it, and say so."""
        owned = AppSettings.get_owned_items()
        change(owned, names)
        AppSettings.set_owned_items(owned)
        self._render_blueprint_lists()
        self.owned_items_changed.emit()
        self.mark_owned_dirty()

    def _export_owned_blueprints(self) -> None:
        """Export the Owned set to a JSON (SCMDB-shaped) or CSV file (#234).

        Format is chosen via the save dialog's own filter dropdown -- same
        pattern as Export Settings -- rather than a separate format-choice
        dialog. Falls back to whichever filter is selected if the user
        types a path with no/an unexpected extension.
        """
        from src.utils.blueprint_export import (
            export_owned_blueprints_csv,
            export_owned_blueprints_json,
        )

        owned = AppSettings.get_owned_items()
        if not owned:
            QMessageBox.information(
                self,
                tr("blueprint_tracker.export_nothing_title"),
                tr("blueprint_tracker.export_nothing_body"),
            )
            return

        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            tr("blueprint_tracker.export_dialog_title"),
            tr("blueprint_tracker.export_default_filename"),
            f"{tr('blueprint_tracker.export_json_filter')};;"
            f"{tr('blueprint_tracker.export_csv_filter')}",
        )
        if not path:
            return

        is_csv = path.lower().endswith(".csv") or (
            not path.lower().endswith(".json")
            and selected_filter == tr("blueprint_tracker.export_csv_filter")
        )
        if is_csv and not path.lower().endswith(".csv"):
            path += ".csv"
        elif not is_csv and not path.lower().endswith(".json"):
            path += ".json"

        content = (
            export_owned_blueprints_csv(owned, self._blueprint_meta)
            if is_csv
            else export_owned_blueprints_json(owned, self._blueprint_meta)
        )
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(content)
        except OSError as e:
            QMessageBox.critical(
                self,
                tr("blueprint_tracker.export_failed_title"),
                tr("blueprint_tracker.export_failed_body",
                   error_type=type(e).__name__, error=e),
            )
            return

        done_body = (
            tr("blueprint_tracker.export_done_singular", path=path) if len(owned) == 1
            else tr("blueprint_tracker.export_done_plural", count=len(owned), path=path)
        )
        QMessageBox.information(
            self,
            tr("blueprint_tracker.export_done_title"),
            done_body,
        )

    def _import_owned_blueprints(self) -> None:
        """Import owned blueprints from a JSON or CSV file (#234).

        Mirrors "Scan Logs for Owned Blueprints": no confirmation step,
        matched names are applied immediately and the [Owned] tag is
        auto-woven into the strings table the same way a log scan does, then
        one summary reports what happened. Additive -- matched items are
        unioned into the current Owned set, never replacing it, the same
        "never un-owns anything" guarantee the arrow buttons and log scan
        already give.
        """
        from src.utils.blueprint_export import (
            InvalidImportFileError,
            match_import_names,
            parse_import_names,
        )
        from src.utils.owned_items import enclosings_from_tag_configs

        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("blueprint_tracker.import_dialog_title"),
            "",
            tr("blueprint_tracker.import_file_filter"),
        )
        if not path:
            return

        enclosings = enclosings_from_tag_configs(AppSettings.get_all_tag_configs())
        try:
            imported_names = parse_import_names(
                path, enclosings=enclosings, written=self._item_names_written)
        except InvalidImportFileError as e:
            QMessageBox.critical(
                self,
                tr("blueprint_tracker.import_invalid_title"),
                tr("blueprint_tracker.import_invalid_body", error=e),
            )
            return

        # #569: a list exported while another language was loaded names its
        # blueprints in that language. They are renamed as a load renames
        # the Owned set, to the name this tab lists for each item or else to
        # its loaded name (#638: mission rewards stay English on every
        # language), and before match_import_names' #372 recovery, which
        # could fold such a name into a shorter item.
        file_names = imported_names
        renamed: dict = {}
        if self._rename_names is not None:
            imported_names, renamed = self._rename_names(imported_names)
        # Any item the game has will do, as in a scan: one that no mission gives
        # any more is still the player's, and before the missions' lists are
        # there (a first start, 4.0.1) hardly a name in the file is on them.
        matched, unmatched = match_import_names(
            imported_names, set(self._blueprint_meta),
            catalogue=self._known_item_names, enclosings=enclosings,
            written=self._item_names_written,
        )
        if renamed:
            # The skipped list names what the file holds: a renamed name that
            # still matched nothing is listed, and counted, as the file
            # spells it.
            unmatched = {nm for nm in file_names if renamed.get(nm, nm) in unmatched}
        skipped_list = "\n".join(sorted(unmatched, key=str.lower))
        if not matched:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle(tr("blueprint_tracker.import_dialog_title"))
            box.setText(tr("blueprint_tracker.import_nothing_matched_body", count=len(unmatched)))
            box.setDetailedText(skipped_list)
            _relabel_details_button(
                box,
                tr("blueprint_tracker.show_skipped_btn"),
                tr("blueprint_tracker.hide_skipped_btn"),
            )
            box.exec()
            return

        owned = AppSettings.get_owned_items()
        # Count only genuinely new names -- matched includes items already
        # owned, and the log-scan flow this mirrors subtracts them before
        # reporting, so a re-import of the same file says "0 added", not
        # the full file size.
        new_names = matched - owned
        if new_names:
            owned.update(new_names)
            AppSettings.set_owned_items(owned)
            self._render_blueprint_lists()
            self.owned_items_changed.emit()
            # owned_items_changed already triggers MainWindow._recompute_owned()
            # -- the same [Owned]-tag re-weave Apply Owned Tags performs -- so
            # mark clean rather than dirty. Mirrors the log-scan flow's #296
            # fix: re-dirtying after work that just happened would leave the
            # button red right after this summary told the user its tags were
            # already applied.
            self.mark_owned_clean()

        # Apart from the rest, so that the number is the one the card went up by.
        not_counted = (new_names.difference(self._blueprint_meta)
                       if has_mission_list(self._blueprint_meta) else set())
        added = len(new_names) - len(not_counted)
        body_parts = []
        if added or not not_counted:
            body_parts.append(
                tr("blueprint_tracker.owned_added_singular") if added == 1
                else tr("blueprint_tracker.owned_added_plural", count=added))
        if not_counted:
            body_parts.append(tr("blueprint_tracker.import_no_mission", count=len(not_counted)))
        if unmatched:
            body_parts.append(tr("blueprint_tracker.import_skipped_note", skipped=len(unmatched)))

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("blueprint_tracker.import_dialog_title"))
        # Own line rather than run together in one paragraph -- the skipped
        # note is a distinct, secondary fact from the main result.
        box.setText("\n\n".join(body_parts))
        if unmatched:
            box.setDetailedText(skipped_list)
            _relabel_details_button(
                box,
                tr("blueprint_tracker.show_skipped_btn"),
                tr("blueprint_tracker.hide_skipped_btn"),
            )
        box.exec()

    # ── Apply Owned Tags dirty-tracking ──────────────────────────────────────
    # Mirrors the Enhancements tab's Generate Enhancements / Save Tag Changes
    # pattern: the button greys out once its own click clears the dirty flag,
    # and lights back up the moment the Owned set changes again — from the
    # arrow buttons (or a double-click) between the lists, or a channel switch
    # (MainWindow calls mark_owned_dirty() there since the reload bypasses
    # this tab's own move method, and the owned set's items may not all be
    # visible bullets in the new channel's data yet).
    #
    # A log scan is *not* one of these cases (#296): MainWindow's scan-finish
    # handler already calls _recompute_owned() itself — the same re-weave
    # Apply Owned Tags performs — before the button is touched, so it calls
    # mark_owned_clean() instead of mark_owned_dirty(). Re-dirtying after
    # work that just happened left the button red right after the scan
    # summary had told the user its tags were applied.
    #
    # Gone in 4.0.1's first redesign of the tab (#668), back by the user's
    # choice: it sits in the card beside the scan and works as it did before.

    def _set_owned_btn_dirty(self, dirty: bool) -> None:
        """Single chokepoint for the button's enabled state, tooltip, and
        text color so none of the three can drift apart."""
        self._owned_dirty = dirty
        self._apply_owned_btn.setEnabled(dirty)
        self._apply_owned_btn.setToolTip(wrapped_tip(
            tr("blueprint_tracker.apply_owned_tag_tooltip") if dirty
            else tr("blueprint_tracker.apply_owned_tag_tooltip_disabled")))
        # The card's plain button, its text in the theme's needs-apply red
        # while there is something to apply. Greyed out otherwise, so the red
        # never shows on a button that cannot be clicked.
        style_card_button(self._apply_owned_btn, lit=False)
        if dirty:
            self._apply_owned_btn.setStyleSheet(_with_text_color(
                self._apply_owned_btn.styleSheet(), get_button_color("needs_apply")))

    def mark_owned_dirty(self) -> None:
        """Public: light the Apply Owned Tags button back up. Called from
        this tab's own moves between the lists, and by MainWindow after a
        channel switch."""
        self._set_owned_btn_dirty(True)

    def mark_owned_clean(self) -> None:
        """Public: grey the Apply Owned Tags button out. Called by
        MainWindow after a log scan's own _recompute_owned() call has
        already done the re-weave the button would otherwise prompt for
        (#296), and by this tab after an import that added names."""
        self._set_owned_btn_dirty(False)

    def _on_apply_owned_clicked(self) -> None:
        self.apply_owned_requested.emit()
        self._set_owned_btn_dirty(False)

    def is_force_rescan_checked(self) -> bool:
        """#308: whether "Rescan all logs" is checked. Read by MainWindow
        when building a scan run, before the one-shot reset below."""
        return self._force_rescan_checkbox.isChecked()

    def reset_force_rescan_checkbox(self) -> None:
        """#308: uncheck "Rescan all logs" once a scan run has consumed it
        (called by MainWindow after the scan queue finishes), so the next
        click defaults back to a normal incremental scan."""
        self._force_rescan_checkbox.setChecked(False)

    def set_scan_logs_enabled(self, enabled: bool) -> None:
        """#386 review: gate the "Scan Logs" button while a scan is running.

        Called by MainWindow around every scan run, manual or the silent
        startup auto-scan. Without this, a click during an in-flight silent
        auto-scan (no progress dialog, easy-to-miss status bar text) hit the
        pre-existing reentrancy guard and did nothing -- no dialog, no
        disabled button, nothing telling the user a scan was already
        running. The disabled tooltip makes that visible instead of silent.
        """
        tip = wrapped_tip(
            tr("blueprint_tracker.scan_logs_tooltip") if enabled
            else tr("blueprint_tracker.scan_logs_already_running_tooltip")
        )
        for button in self._scan_buttons:
            button.setEnabled(enabled)
            button.setToolTip(tip)

    def set_generate_locked(self, reason: str) -> None:
        """Grey Generate Enhancements out while a job it would run beside is
        running (#483), with the *reason* as its tooltip. "" lights it."""
        self._generate_lock_reason = reason
        self._generate_step.button.setEnabled(not reason)
        self._generate_step.button.setToolTip(
            wrapped_tip(reason or tr("enhancements.generate_enabled_tooltip")))
