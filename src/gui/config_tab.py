"""Configuration tab for Smart Citizen."""
import logging
import os
from pathlib import Path
from datetime import datetime

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QLineEdit, QPushButton, QLabel, QFileDialog, QMessageBox,
    QDialog, QDialogButtonBox, QGridLayout, QBoxLayout, QStyle,
)
from PyQt6.QtCore import pyqtSignal, QEvent, QTimer

from src.gui.features_box import FeaturesBox
from src.gui.tab_pieces import (
    BUSY, GOOD, MISSING, WAITING, WARNING_COLOR, RowBox, RowLabel, RowPicker, RowTick,
    StatusCard, row_about, row_button, row_name, shade, style_card_button, wrapped_tip,
)
from src.gui.theme import (
    AVAILABLE_THEMES, THEME_LIGHT, THEME_DARK, THEME_SCLE, THEME_ODW, host_in_scroll_area,
)
from src.gui.tray import tray_available
from src.utils import build_mode
from src.utils.i18n import tr
from src.utils.install_scanner import same_path
from src.utils.pak_extractor import base_ini_is_fresh, windows_reason
from src.utils.settings import (
    AppSettings,
    CACHE_FOLDER_REFUSED,
    CACHE_FOLDER_UNREACHABLE,
    cache_folder_failure,
)
from src.utils.user_ini_manager import migrate_user_data_dir

logger = logging.getLogger(__name__)

# Display labels that diverge from the generic folder-name transform
# (lang.replace("_", " ").title()) used by _populate_language_combo below --
# either because the word order that transform produces is wrong (e.g.
# "chinese_traditional" -> "Chinese Traditional" reads backwards) or because
# the label needs to carry extra context up front, before the user selects
# it.
_LANGUAGE_COMBO_LABEL_OVERRIDES = {
    "chinese_traditional": "Traditional Chinese",
}

# The gap between the two columns of boxes.
COLUMN_GAP = 18
# The card's buttons are all one size.
CARD_BUTTON_SIZE = (170, 40)
# The least a folder box is squeezed to. The whole path is in it all the same.
FIELD_WIDTH = 110


class ConfigTab(QWidget):
    """Configuration tab: how the game files stand on a card, then the game's
    folder, channel and language, the tools, and the app's own settings, a row
    each (4.0.1). Every choice is saved as it is made and then announced."""

    merge_requested = pyqtSignal()
    p4k_extract_requested = pyqtSignal()
    import_ini_requested = pyqtSignal()
    # Emitted when the user clicks the "Reset user.ini" Tools button.
    # MainWindow runs the confirmation dialog and the actual file work so
    # this tab stays decoupled from filesystem state + reload orchestration.
    reset_user_ini_requested = pyqtSignal()
    # Emitted when the user clicks "Restore user.ini" — MainWindow lists the
    # rotating snapshots and lets the user pick one to restore (#172).
    restore_user_ini_requested = pyqtSignal()
    # Emitted after the user picks a new channel in the combo AND the choice
    # has already been persisted via AppSettings.set_active_channel(). Main
    # window listens and triggers a reload against the new channel's data.
    channel_changed = pyqtSignal(str)
    # Emitted when the user clicks the "Check for Updates" button in Tools.
    # MainWindow owns the update-check worker and writes results back via
    # set_update_status() so this tab stays decoupled from the network path.
    check_updates_requested = pyqtSignal()
    # Emitted after the Smart Citizen data folder override has been saved.
    # MainWindow re-syncs source paths and reloads against the new location.
    data_dir_changed = pyqtSignal(str)
    # Emitted after the DataForge cache folder override has been saved AND
    # the user confirmed (in the re-extraction dialog) that the cache should
    # be rebuilt against the new location. MainWindow listens and triggers
    # P4K extraction. If the user picked "delete old cache after re-extract",
    # the old path is also stashed in AppSettings.PENDING_CACHE_CLEANUP for
    # the post-extract cleanup step.
    cache_dir_changed = pyqtSignal(str)
    # Emitted when the user picks a different language. MainWindow listens and
    # triggers a merge+reload so the table reflects the new language strings.
    language_changed = pyqtSignal(str)
    # Emitted when Map Language File changes the override for the *currently
    # selected* language (#409 follow-up). Switching away and back already
    # re-ran _apply_language_base_source; without this, a freshly mapped file
    # only takes effect on the next switch, not immediately.
    language_source_changed = pyqtSignal(str)
    # Emitted by the Settings Backup buttons. MainWindow owns the file
    # dialogs, the zip I/O (src/utils/settings_profile.py), and the
    # post-import restart flow so this tab stays presentation-only.
    # Smart Sync (#567): the folder was chosen (its path) or turned off ("").
    smart_sync_folder_changed = pyqtSignal(str)
    export_settings_requested = pyqtSignal()
    import_settings_requested = pyqtSignal()
    # Emitted when Preview Apply is clicked, before the preview reads
    # anything. MainWindow saves the category ticks pending on the
    # Enhancements tab, as Apply Enhancements does first, so the preview shows
    # what Apply would write (#532). A direct connection, so it runs before
    # the preview goes on.
    preview_starting = pyqtSignal()
    # Emitted when Minimize to Tray is ticked or unticked, once the setting is
    # saved. MainWindow hands it to its TrayController (src/gui/tray.py).
    minimize_to_tray_changed = pyqtSignal(bool)
    # Emitted when Include discovered items is ticked or unticked, once the
    # setting is saved. Apply would write another file then, so MainWindow
    # lights its button up again: a green one is disabled.
    include_new_changed = pyqtSignal()
    # The same for Show patch reminder in game (#839).
    patch_reminder_changed = pyqtSignal()
    # A Features switch the player turned on or off (name, on); already saved.
    feature_toggled = pyqtSignal(str, bool)

    def __init__(self):
        super().__init__()
        # While an extraction or a generation runs, what it depends on is
        # locked and the card says why (#483).
        self._data_locations_locked = False
        self._update_check_running = False
        # How the game files stand, for the card (_refresh_p4k_status).
        self._p4k_found = False
        self._needs_extract = False
        # The active channel while it is not installed under the game folder,
        # and what the channel list was last made from (_installed_channels).
        self._missing_channel = ""
        self._channels_shown: tuple = ()
        self._abouts: "dict[str, RowLabel]" = {}
        self.setup_ui()

    def setup_ui(self):
        """A card that says how the game files stand, then two columns of
        boxes: the game and its tools, and this app's own settings."""
        # Built into a content widget that a scroll area hosts, so the tab
        # scrolls on a small window instead of squeezing its controls (#98).
        content = self._content = QWidget()
        content.installEventFilter(self)
        self._page = QVBoxLayout(content)
        self._page.setContentsMargins(16, 12, 16, 10)
        self._page.setSpacing(8)
        self._page.addWidget(self._build_card())
        # Which parts of the app are on (5.0.0): off hides a tab and stops
        # its work, and keeps its data.
        self.features_box = FeaturesBox()
        self.features_box.toggled.connect(self.feature_toggled.emit)
        self._page.addWidget(self.features_box)
        # Side by side, or under each other where the window is too narrow
        # for both (_arrange).
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._columns.setSpacing(COLUMN_GAP)
        self._halves = [
            self._build_column(self._build_star_citizen_box(), self._build_tools_box(),
                               self._build_sc_tools_box()),
            self._build_column(self._build_appearance_box(), self._build_backup_box(),
                               self._build_smart_sync_box(), self._build_data_box()),
        ]
        for half in self._halves:
            self._columns.addWidget(half, 1)
        self._page.addLayout(self._columns)
        self._page.addStretch()
        host_in_scroll_area(self, content)
        self._populate_language_combo()
        self.retranslate_ui()
        self.refresh_styles()

    # ── The card ─────────────────────────────────────────────────────────────

    def _build_card(self) -> StatusCard:
        """Base localization: whether Data.p4k is there and base.ini matches
        it, with the button for what to do next. The guided tour points at it."""
        card = self._p4k_group = StatusCard()
        self._p4k_title_label = QLabel()
        self._p4k_title_label.setStyleSheet("font-weight: bold; font-size: 16px;")
        self._p4k_status_label = row_about()
        # In its place while a job runs: why the folders, channel and language
        # are greyed out (#483).
        self._job_lock_label = row_about()
        for label in (self._p4k_title_label, self._p4k_status_label, self._job_lock_label):
            card.words.addWidget(label)
        # Where there is no Data.p4k to extract from, the way to one.
        self._card_check_btn = QPushButton()
        self._card_check_btn.clicked.connect(lambda: self._check_other_installs(deep=False))
        self._card_browse_btn = QPushButton()
        self._card_browse_btn.clicked.connect(self._browse_game_path)
        self._extract_btn = QPushButton()
        self._extract_btn.clicked.connect(self.p4k_extract_requested.emit)
        for button in (self._card_check_btn, self._card_browse_btn, self._extract_btn):
            button.setMinimumSize(*CARD_BUTTON_SIZE)
            card.buttons.addWidget(button)
        return card

    def extract_step_target(self) -> QWidget:
        """What the guided tour's Extract step points at: the button, or the
        card while there is no Data.p4k and so no button on it."""
        return self._p4k_group if self._extract_btn.isHidden() else self._extract_btn

    def _show_card(self) -> None:
        """The card as things stand: a job at work, no Data.p4k found, a
        base.ini to extract, or nothing to do."""
        locked, missing = self._data_locations_locked, not self._p4k_found
        self._p4k_group.set_look(
            BUSY if locked else MISSING if missing else WAITING if self._needs_extract else GOOD)
        self._p4k_status_label.setVisible(not locked)
        self._job_lock_label.setVisible(locked)
        self._card_check_btn.setVisible(missing)
        self._card_browse_btn.setVisible(missing)
        self._extract_btn.setVisible(not missing)
        style_card_button(self._card_check_btn, lit=False)
        style_card_button(self._card_browse_btn, lit=True)
        style_card_button(self._extract_btn, lit=self._needs_extract)

    # ── The boxes ────────────────────────────────────────────────────────────

    @staticmethod
    def _build_column(*boxes: RowBox) -> QWidget:
        half = QWidget()
        rows = QVBoxLayout(half)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        for box in boxes:
            rows.addWidget(box)
        rows.addStretch()
        return half

    def _about(self, name: str) -> RowLabel:
        """The line about a row, its text ``config.<name>_about``."""
        label = self._abouts[name] = row_about()
        return label

    @staticmethod
    def _button(on_click) -> QPushButton:
        button = row_button()
        button.clicked.connect(on_click)
        return button

    @staticmethod
    def _picker(*choices: str) -> RowPicker:
        """A drop-down of *choices* (setting values, their texts set by
        ``retranslate_ui``). The mouse wheel scrolls the page over it: over a
        plain one it switched the channel or the language by accident."""
        combo = RowPicker()
        for choice in choices:
            combo.addItem("", choice)
        return combo

    @staticmethod
    def _field(text: str, on_edited=None) -> QLineEdit:
        """A folder box."""
        field = QLineEdit(text)
        field.setMinimumWidth(FIELD_WIDTH)
        if on_edited is not None:
            field.editingFinished.connect(on_edited)
        return field

    def _build_star_citizen_box(self) -> RowBox:
        """The game: where it is installed, and the channel and the language
        the app reads and writes."""
        box = self._loc_group = RowBox()
        self._install_label = row_name()
        root = AppSettings.get_sc_install_root()
        self.game_path_input = self._field(
            os.path.normpath(root) if root else "", self._save_game_path)
        self._game_browse_btn = self._button(self._browse_game_path)
        # It answers what the folder box raises, "is this the install I
        # actually play?" (#385): a second install the RSI Launcher drives
        # instead makes every apply a silent no-op, and nothing else in the app
        # can surface that. A lambda, not a bare connect: clicked(bool) would
        # land its `checked` argument in the `deep` parameter.
        self._dupe_check_btn = self._button(lambda: self._check_other_installs(deep=False))
        box.add_row("folder", self._install_label, self.game_path_input,
                    self._game_browse_btn, self._dupe_check_btn)

        # LIVE / PTU / EPTU / HOTFIX / TECH-PREVIEW. The line about it gives
        # way to a warning while the active one is not installed.
        self._channel_label = row_name()
        self._channel_hint_label = row_about()
        self.channel_combo = self._picker()
        self.channel_combo.currentIndexChanged.connect(self._on_channel_changed)
        box.add_row("channel", self._channel_label, self._channel_hint_label, self.channel_combo)

        self._language_label = row_name()
        self._map_lang_btn = self._button(self._open_language_source_dialog)
        self.language_combo = self._picker()
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        box.add_row("language", self._language_label, self._about("language"),
                    self._map_lang_btn, self.language_combo)
        for label, control in ((self._install_label, self.game_path_input),
                               (self._channel_label, self.channel_combo),
                               (self._language_label, self.language_combo)):
            label.setBuddy(control)
        return box

    def _build_tools_box(self) -> RowBox:
        """user.ini, Preview Apply, the discovered items, the patch reminder
        and the updates. A button that says what it does needs no name at the
        start of its row."""
        box = self._tools_group = RowBox()
        self._import_btn = self._button(self.import_ini_requested.emit)
        box.add_row("import", None, self._about("import_ini"), self._import_btn)
        self._restore_user_ini_btn = self._button(self.restore_user_ini_requested.emit)
        box.add_row("restore", None, self._about("restore_user_ini"), self._restore_user_ini_btn)
        self._reset_user_ini_btn = self._button(self.reset_user_ini_requested.emit)
        box.add_row("reset", None, self._about("reset_user_ini"), self._reset_user_ini_btn)
        self._preview_btn = self._button(self._on_preview_clicked)
        box.add_row("preview", None, self._about("preview_apply"), self._preview_btn)

        self._include_new_label = row_name()
        self.include_new_cb = RowTick()
        self.include_new_cb.setChecked(AppSettings.get_include_new_lines())
        self.include_new_cb.toggled.connect(self._on_include_new_toggled)
        box.add_row("discovered", self._include_new_label, self._about("include_new"),
                    self.include_new_cb)

        self._patch_reminder_label = row_name()
        self.patch_reminder_cb = RowTick()
        self.patch_reminder_cb.setChecked(AppSettings.get_patch_reminder())
        self.patch_reminder_cb.toggled.connect(self._on_patch_reminder_toggled)
        box.add_row("play", self._patch_reminder_label, self._about("patch_reminder"),
                    self.patch_reminder_cb)

        self._check_updates_btn = self._button(self.check_updates_requested.emit)
        self._update_status_label = QLabel("")
        self._update_status_label.setProperty("role", "secondary")
        self._update_status_label.setStyleSheet("font-size: 12px;")
        box.add_row("updates", None, self._about("check_updates"),
                    self._update_status_label, self._check_updates_btn)
        return box

    def _build_sc_tools_box(self) -> RowBox:
        """Maintenance for the game's own files."""
        box = self._sc_tools_group = RowBox()
        self._sc_tools_desc_label = row_about()
        self._clear_shader_cache_btn = self._button(self._clear_shader_cache)
        box.add_row("shaders", None, self._sc_tools_desc_label, self._clear_shader_cache_btn)
        return box

    def _build_appearance_box(self) -> RowBox:
        """How the app looks and behaves on this PC."""
        box = self._appearance_group = RowBox()
        self._theme_label = row_name()
        self.theme_combo = self._picker(THEME_SCLE, THEME_LIGHT, THEME_DARK, THEME_ODW)
        self.theme_combo.setCurrentIndex(
            max(self.theme_combo.findData(AppSettings.get_theme()), 0))
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        box.add_row("theme", self._theme_label, self._about("theme"), self.theme_combo)

        self._font_size_label = row_name()
        self.font_size_combo = self._picker(*AppSettings.FONT_SIZES)
        self.font_size_combo.setCurrentIndex(
            max(self.font_size_combo.findData(AppSettings.get_font_size()), 0))
        self.font_size_combo.currentIndexChanged.connect(self._on_font_size_changed)
        box.add_row("font", self._font_size_label, self._about("font_size"), self.font_size_combo)
        self._theme_label.setBuddy(self.theme_combo)
        self._font_size_label.setBuddy(self.font_size_combo)

        # Greyed out while the desktop has no system tray to minimize to.
        self._tray_label = row_name()
        self.minimize_to_tray_cb = RowTick()
        self.minimize_to_tray_cb.setChecked(AppSettings.get_minimize_to_tray())
        self.minimize_to_tray_cb.toggled.connect(self._on_minimize_to_tray_toggled)
        box.add_row("tray", self._tray_label, self._about("minimize_to_tray"),
                    self.minimize_to_tray_cb)

        self._tutorial_label = row_name()
        self.disable_tutorial_cb = RowTick()
        self.disable_tutorial_cb.setChecked(AppSettings.get_tutorial_disabled())
        self.disable_tutorial_cb.toggled.connect(AppSettings.set_tutorial_disabled)
        box.add_row("tour", self._tutorial_label, self._about("disable_tutorial"),
                    self.disable_tutorial_cb)
        return box

    def _build_backup_box(self) -> RowBox:
        """Every setting and edit in one file (Export / Import Settings)."""
        box = self._backup_group = RowBox()
        self._export_settings_btn = self._button(self.export_settings_requested.emit)
        self._import_settings_btn = self._button(self.import_settings_requested.emit)
        box.add_row("backup", None, self._about("export_settings"),
                    self._export_settings_btn, self._import_settings_btn)
        return box

    def _build_smart_sync_box(self) -> RowBox:
        """Owned blueprints, edits and settings shared through a folder the
        player's cloud app already syncs (#567). Off until one is chosen."""
        box = self._smart_sync_group = RowBox()
        self.smart_sync_input = self._field(self._shown_smart_sync_folder())
        self.smart_sync_input.setReadOnly(True)
        self._smart_sync_browse_btn = self._button(self._browse_smart_sync_folder)
        self._smart_sync_off_btn = self._button(self._turn_smart_sync_off)
        box.add_row("sync", None, self.smart_sync_input,
                    self._smart_sync_browse_btn, self._smart_sync_off_btn)
        # What it is for, always, and under it how the last sync went.
        self._smart_sync_about_label = row_about()
        box.add_line(self._smart_sync_about_label)
        self._smart_sync_status_label = row_about()
        box.add_line(self._smart_sync_status_label)
        # What the label says, kept so a language switch can say it again.
        self._smart_sync_state = ""
        self._smart_sync_values: dict = {}
        return box

    def _build_data_box(self) -> RowBox:
        """Where this app keeps its files. The DataForge cache has a folder of
        its own, so the ~1.2 GB and ~31k files of it can go to a fast local
        drive while user.ini stays where it is. Both defaults stay out of
        OneDrive: %LOCALAPPDATA%, or <exe-dir>/data/cache/ in a portable."""
        box = self._data_group = RowBox()
        self._app_data_label = row_name()
        self.data_dir_input = self._field(
            os.path.normpath(str(AppSettings.get_user_data_dir())), self._save_data_dir)
        self._data_browse_btn = self._button(self._browse_data_dir)
        self._data_reset_btn = self._button(self._reset_data_dir)
        box.add_row("folder", self._app_data_label, self.data_dir_input,
                    self._data_browse_btn, self._data_reset_btn)
        self._cache_label = row_name()
        self.cache_dir_input = self._field("", self._cache_dir_edited)
        self._show_saved_cache_dir()
        self._cache_browse_btn = self._button(self._browse_cache_dir)
        self._cache_reset_btn = self._button(self._reset_cache_dir)
        box.add_row("cache", self._cache_label, self.cache_dir_input,
                    self._cache_browse_btn, self._cache_reset_btn)
        self._app_data_label.setBuddy(self.data_dir_input)
        self._cache_label.setBuddy(self.cache_dir_input)
        return box

    # ── The shape of the page ────────────────────────────────────────────────

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._arrange()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if watched is self._content:
            # What a part needs is known only once it has shown with its own
            # font, after the first resize, and changes with its text.
            if event.type() == QEvent.Type.LayoutRequest:
                self._arrange()
            # The window is in front again, perhaps after the launcher that
            # has just installed or patched the game.
            elif event.type() == QEvent.Type.WindowActivate:
                self._look_at_the_game_again()
        return super().eventFilter(watched, event)

    def _arrange(self) -> None:
        """Both columns side by side while there is room for what each needs,
        else the second under the first."""
        self._line_up()
        margins = self._page.contentsMargins()
        # As if the scroll bar showed, so that it coming or going changes
        # nothing here (which could make it come and go without end).
        room = (self.width() - margins.left() - margins.right()
                - self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent))
        needed = sum(half.minimumSizeHint().width() for half in self._halves) + COLUMN_GAP
        self._columns.setDirection(
            QBoxLayout.Direction.LeftToRight if needed <= room
            else QBoxLayout.Direction.TopToBottom)

    def _line_up(self) -> None:
        """Two sizes for the buttons and drop-downs in the boxes, so that they
        line up: a big one, and a small one beside a folder box. The big one is
        as wide as the widest drop-down, or the widest button of its column in
        a language where that is wider. Each column has its own, and Map
        Language File beside a drop-down too: some of those buttons are so long
        that a small window would lose its two columns."""
        pickers = self.channel_combo, self.language_combo, self.theme_combo, self.font_size_combo
        big = (
            (self._dupe_check_btn, self.channel_combo, self.language_combo, self._import_btn,
             self._restore_user_ini_btn, self._reset_user_ini_btn, self._preview_btn,
             self._check_updates_btn, self._clear_shader_cache_btn),
            (self._map_lang_btn,),
            (self.theme_combo, self.font_size_combo, self._export_settings_btn,
             self._import_settings_btn))
        small = (self._game_browse_btn, self._smart_sync_browse_btn, self._smart_sync_off_btn,
                 self._data_browse_btn, self._data_reset_btn, self._cache_browse_btn,
                 self._cache_reset_btn)
        groups = [(controls, pickers) for controls in big] + [(small, ())]
        height = max(control.sizeHint().height()
                     for controls, _ in groups for control in controls)
        for controls, matched in groups:
            width = max(control.sizeHint().width() for control in (*controls, *matched))
            for control in controls:
                control.setMinimumSize(width, height)

    def _boxes(self) -> tuple:
        return (self.features_box, self._loc_group, self._tools_group, self._sc_tools_group,
                self._appearance_group,
                self._backup_group, self._smart_sync_group, self._data_group)

    def refresh_styles(self) -> None:
        """Re-apply the theme's colors (MainWindow calls this after a live
        theme swap, with its toolbar buttons)."""
        for box in self._boxes():
            box.refresh_styles()
        self._show_channel_hint()
        self._show_card()

    # ── Retranslation ─────────────────────────────────────────────────────────

    def retranslate_ui(self) -> None:
        """Set every text on the tab: as it is built, and again after a
        language switch."""
        for box, name in (
                (self._loc_group, "star_citizen"), (self._tools_group, "tools"),
                (self._sc_tools_group, "sc_tools"), (self._appearance_group, "appearance"),
                (self._backup_group, "backup"), (self._smart_sync_group, "smart_sync"),
                (self._data_group, "data")):
            box.setTitle(tr(f"config.{name}_group"))
        self.features_box.retranslate_ui()
        for name, label in self._abouts.items():
            label.setText(tr(f"config.{name}_about"))
        for widget, key in (
                (self._p4k_title_label, "p4k_group"), (self._sc_tools_desc_label, "sc_tools_desc"),
                (self._install_label, "installation_label"),
                (self._channel_label, "channel_label"), (self._language_label, "language_label"),
                (self._theme_label, "theme_label"), (self._font_size_label, "font_size_label"),
                (self._app_data_label, "app_data_label"),
                (self._cache_label, "dataforge_cache_label"),
                (self._card_check_btn, "dupe_check_btn"), (self._dupe_check_btn, "dupe_check_btn"),
                (self._extract_btn, "extract_btn"), (self._map_lang_btn, "map_language_btn"),
                (self._import_btn, "import_ini_btn"),
                (self._restore_user_ini_btn, "restore_user_ini_btn"),
                (self._reset_user_ini_btn, "reset_user_ini_btn"),
                (self._preview_btn, "preview_apply_btn"),
                (self._check_updates_btn, "check_updates_btn"),
                (self._clear_shader_cache_btn, "clear_shader_cache_btn"),
                (self._export_settings_btn, "export_settings_btn"),
                (self._import_settings_btn, "import_settings_btn"),
                (self._smart_sync_off_btn, "smart_sync_off_btn"),
                (self._data_reset_btn, "reset_btn"), (self._cache_reset_btn, "reset_btn")):
            widget.setText(tr(f"config.{key}"))
        for button in (self._card_browse_btn, self._game_browse_btn, self._data_browse_btn,
                       self._cache_browse_btn, self._smart_sync_browse_btn):
            button.setText(tr("config.browse_btn"))
        for label, box, key in (
                (self._include_new_label, self.include_new_cb, "include_new_cb"),
                (self._patch_reminder_label, self.patch_reminder_cb, "patch_reminder_cb"),
                (self._tray_label, self.minimize_to_tray_cb, "minimize_to_tray_cb"),
                (self._tutorial_label, self.disable_tutorial_cb, "disable_tutorial_cb")):
            label.setText(tr(f"config.{key}"))
            box.setText(tr(f"config.{key}"))
        for field, key in ((self.game_path_input, "game_path_placeholder"),
                           (self.smart_sync_input, "smart_sync_placeholder")):
            field.setPlaceholderText(tr(f"config.{key}"))
        for combo, names in ((self.theme_combo, ("default", "light", "dark", "odw")),
                             (self.font_size_combo, ("small", "medium", "large"))):
            prefix = "theme" if combo is self.theme_combo else "font_size"
            for i, name in enumerate(names):
                combo.setItemText(i, tr(f"config.{prefix}_{name}"))
        self._retranslate_tips()
        # These write the texts that change: the channel list's not-installed
        # tooltips and hint, the Data.p4k status and the last sync. A switch
        # once left them in the old language until the next change (#540).
        self.set_smart_sync_status(self._smart_sync_state, **self._smart_sync_values)
        self._populate_channel_combo()
        self._refresh_p4k_status()
        self._refresh_minimize_to_tray_box()
        self._refresh_locked_controls()
        self._arrange()

    def _retranslate_tips(self) -> None:
        """What each control does, on the control and on its row's words. A
        box's own paragraph shows wherever a part of it has no tip."""
        for box, key in ((self._p4k_group, "p4k_desc"), (self._loc_group, "installation_desc"),
                         (self._tools_group, "tools_desc"), (self._backup_group, "backup_desc"),
                         (self._smart_sync_group, "smart_sync_desc"),
                         (self._data_group, "data_desc")):
            box.setToolTip(wrapped_tip(tr(f"config.{key}")))
        abouts = self._abouts
        for widgets, key in (
                ((self._extract_btn,), "extract_tooltip"),
                ((self._card_check_btn, self._dupe_check_btn), "dupe_check_tooltip"),
                ((self._card_browse_btn, self._game_browse_btn), "browse_game_tooltip"),
                ((self.game_path_input,), "game_path_tooltip"),
                ((self._channel_label, self.channel_combo), "channel_tooltip"),
                ((self._language_label, abouts["language"], self.language_combo),
                 "language_tooltip"),
                ((self._map_lang_btn,), "map_language_tooltip"),
                ((abouts["import_ini"], self._import_btn), "import_ini_tooltip"),
                ((abouts["restore_user_ini"], self._restore_user_ini_btn),
                 "restore_user_ini_tooltip"),
                ((abouts["reset_user_ini"], self._reset_user_ini_btn), "reset_user_ini_tooltip"),
                ((abouts["preview_apply"], self._preview_btn), "preview_apply_tooltip"),
                ((self._include_new_label, abouts["include_new"], self.include_new_cb),
                 "include_new_tooltip"),
                ((self._patch_reminder_label, abouts["patch_reminder"], self.patch_reminder_cb),
                 "patch_reminder_tooltip"),
                ((abouts["check_updates"], self._check_updates_btn), "check_updates_tooltip"),
                ((self._sc_tools_desc_label, self._clear_shader_cache_btn),
                 "clear_shader_cache_tooltip"),
                ((self._theme_label, abouts["theme"], self.theme_combo), "theme_tooltip"),
                ((self._font_size_label, abouts["font_size"], self.font_size_combo),
                 "font_size_tooltip"),
                ((self._tutorial_label, abouts["disable_tutorial"], self.disable_tutorial_cb),
                 "disable_tutorial_tooltip"),
                ((abouts["export_settings"], self._export_settings_btn), "export_settings_tooltip"),
                ((self._import_settings_btn,), "import_settings_tooltip"),
                ((self._smart_sync_browse_btn,), "smart_sync_browse_tooltip"),
                ((self._smart_sync_off_btn,), "smart_sync_off_tooltip"),
                ((self.data_dir_input,), "data_dir_tooltip"),
                ((self._data_browse_btn,), "browse_data_tooltip"),
                ((self._data_reset_btn,), "reset_data_tooltip"),
                ((self.cache_dir_input,), "cache_dir_tooltip"),
                ((self._cache_browse_btn,), "browse_cache_tooltip"),
                ((self._cache_reset_btn,), "reset_cache_tooltip")):
            for widget in widgets:
                widget.setToolTip(wrapped_tip(tr(f"config.{key}")))
        if build_mode.IS_PORTABLE:
            # Greyed out (_refresh_folder_controls), so why instead of what.
            for widget in (self._app_data_label, self.data_dir_input, self._data_browse_btn,
                           self._data_reset_btn):
                widget.setToolTip(wrapped_tip(tr("config.data_dir_portable_tooltip")))

    # ── Theme ────────────────────────────────────────────────────────────────

    def _on_theme_changed(self, _index: int):
        """Defer the actual swap to the next event-loop tick. Running
        app.setPalette() directly from a QComboBox.currentIndexChanged slot
        crashes Qt 6 because the combo's event chain hasn't finished unwinding.
        """
        theme = self.theme_combo.currentData()
        if theme not in AVAILABLE_THEMES:
            return
        QTimer.singleShot(0, lambda: self._apply_theme_change(theme))

    def _apply_theme_change(self, theme: str):
        """Persist and apply the theme. Runs via QTimer.singleShot so we're
        outside the combo's event handling — required for setPalette safety."""
        from PyQt6.QtWidgets import QApplication
        from src.gui.theme import apply_theme
        AppSettings.set_theme(theme)
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, theme)
        mw = self.window()
        if hasattr(mw, "refresh_action_buttons"):
            mw.refresh_action_buttons()

    # ── Font size ────────────────────────────────────────────────────────────

    def _on_font_size_changed(self, _index: int):
        """Persist the size and offer a restart: it is a Qt scale factor,
        which only takes effect when the app starts (src/utils/ui_scale.py).
        Deferred like the theme swap so the prompt opens outside the
        combo's own event handling."""
        size = self.font_size_combo.currentData()
        if size not in AppSettings.FONT_SIZES or size == AppSettings.get_font_size():
            return
        AppSettings.set_font_size(size)
        QTimer.singleShot(0, self._prompt_font_size_restart)

    def _prompt_font_size_restart(self):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("config.font_size_restart_title"))
        box.setText(tr("config.font_size_restart_body"))
        restart_btn = box.addButton(
            tr("settings_backup.restart_now_btn"), QMessageBox.ButtonRole.AcceptRole
        )
        box.addButton(
            tr("settings_backup.restart_later_btn"), QMessageBox.ButtonRole.RejectRole
        )
        box.setDefaultButton(restart_btn)
        box.exec()
        if box.clickedButton() is restart_btn:
            mw = self.window()
            if hasattr(mw, "restart_app"):
                mw.restart_app()

    def _on_include_new_toggled(self, checked: bool):
        AppSettings.set_include_new_lines(checked)
        self.include_new_changed.emit()

    def _on_patch_reminder_toggled(self, checked: bool):
        AppSettings.set_patch_reminder(checked)
        self.patch_reminder_changed.emit()

    def _on_minimize_to_tray_toggled(self, checked: bool):
        """Save Minimize to Tray and tell MainWindow, which turns its tray
        icon on or off at once (src/gui/tray.py)."""
        AppSettings.set_minimize_to_tray(checked)
        self.minimize_to_tray_changed.emit(checked)

    def _refresh_minimize_to_tray_box(self) -> None:
        """Grey Minimize to Tray out, with a tooltip that says why, while the
        desktop has no system tray. The build, a language switch and every
        showing of the tab ask, so a switch shows what a restart shows and a
        tray that appeared after the start (a start before the taskbar was
        up) makes the box usable without a restart."""
        available = tray_available()
        tip = wrapped_tip(tr("config.minimize_to_tray_tooltip") if available
                          else tr("config.minimize_to_tray_unavailable_tooltip"))
        for widget in (self._tray_label, self._abouts["minimize_to_tray"],
                       self.minimize_to_tray_cb):
            widget.setEnabled(available)
            widget.setToolTip(tip)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_minimize_to_tray_box()
        self._look_at_the_game_again()

    # ── Game path ────────────────────────────────────────────────────────────

    def _save_game_path(self) -> bool:
        """Save the SC install root when editing finishes, and refresh the
        channel combo so per-channel enable/disable reflects the new root.

        Returns whether the value was actually applied. An empty field is a
        deliberate clear and counts as applied; a non-empty path that fails
        the exists() check does not. Most callers (manual typing, Browse) are
        fine ignoring this -- the field itself still shows what was rejected.
        ``_use_install_root`` is the one caller that needs to know, since it
        would otherwise close its results dialog as if a picked install had
        been applied when it silently was not (#385 review).

        Not while a job runs (#483): the field is locked then, and an install
        scan that finished meanwhile must not change the game folder through
        its results dialog either. The Config tab says why.
        """
        if self._data_locations_locked:
            return False
        game_path = self.game_path_input.text().strip()
        if game_path:
            # Normalize to native separators (backslashes on Windows). Qt's
            # QFileDialog returns POSIX-style forward slashes and Path.resolve()
            # also yields forward slashes in some flows; without this the field
            # toggles between styles depending on how the path arrived.
            game_path = os.path.normpath(game_path)
            self.game_path_input.setText(game_path)
        if game_path and not Path(game_path).exists():
            logger.warning(f"SC install root does not exist: {game_path}")
            return False
        AppSettings.set_sc_install_root(game_path)  # also syncs legacy GAME_INSTALL_PATH
        self._populate_channel_combo()
        self._refresh_p4k_status()
        return True

    def _browse_game_path(self):
        start_dir = self.game_path_input.text().strip() or str(AppSettings.get_sc_install_root())
        path = QFileDialog.getExistingDirectory(
            self, tr("config.select_sc_root"), start_dir
        )
        if path:
            self.game_path_input.setText(path)
            self._save_game_path()

    # ── Star Citizen Tools: shader cache ─────────────────────────────────────

    def _clear_shader_cache(self):
        """Open the list of shader cache folders, each with Clean and Remove."""
        from src.gui.shader_cache_dialog import ShaderCacheDialog
        from src.utils.shader_cache import get_shader_cache_root

        # The dialog scans the folders and shows its own "none found" line.
        ShaderCacheDialog(get_shader_cache_root(), self).exec()

    # ── Duplicate-install check (2.4) ────────────────────────────────────────

    def _check_other_installs(self, deep: bool = False):
        """Scan for every Star Citizen install and show the results dialog.

        Runs in :class:`InstallScanWorker` even for the quick scan: reading
        each install's applied global.ini for the apply watermark is cheap
        warm but measured at 26 s cold, which would freeze the window.

        Re-entry guard (#385 review): the dialog's own "Scan all drives"
        button stays enabled for the whole deep scan (`set_report` only
        touches it once a report arrives), and the deep walk is slow by
        design -- exactly the window a second click needs. Without this, a
        second call reassigns `self._dupe_worker`/`self._dupe_progress` to
        the new scan, and the first worker's `finished` handler hits the
        (correct, already-tested) stale-worker identity check and returns
        before ever closing its own progress dialog -- an orphaned progress
        window left on screen for the life of the app.
        """
        if getattr(self, "_dupe_worker", None) is not None:
            return

        from src.gui.workers import AnimatedProgressDialog, InstallScanWorker

        for button in (self._dupe_check_btn, self._card_check_btn):
            button.setEnabled(False)
        # Parent to the results dialog when one is already open (a deep scan
        # launched from inside it) so the progress window stacks above that
        # modal instead of behind it.
        open_dialog = getattr(self, "_dupe_dialog", None)
        progress_parent = open_dialog if (open_dialog and open_dialog.isVisible()) else self
        # A quick scan has nothing meaningful to cancel and finishes in a
        # blink; only the drive walk gets a working Cancel button (passing
        # real button text here, not just wiring .canceled below, is what
        # actually makes Qt create one — #385 review).
        cancel_text = tr("config.dupe_deep_scan_cancel_btn") if deep else None
        self._dupe_progress = AnimatedProgressDialog(
            tr("config.dupe_scanning"), progress_parent, title=tr("config.dupe_title"),
            cancel_text=cancel_text,
        )
        # Hard backstop on top of the label eliding in InstallScanWorker:
        # QProgressDialog grows to fit its label and never shrinks, so without
        # a cap one long path stretches it across the screen for the rest of
        # the scan. 560 comfortably fits an elided path at this font size.
        self._dupe_progress.setMaximumWidth(560)
        if deep:
            self._dupe_progress.canceled.connect(self._cancel_install_scan)

        self._dupe_worker = InstallScanWorker(deep=deep)
        self._dupe_worker.progress_pct.connect(self._dupe_progress.set_progress)
        self._dupe_worker.error.connect(self._on_install_scan_error)
        # w=self._dupe_worker binds at connect time, not call time -- this is
        # how _on_install_scan_finished tells "the worker that just finished"
        # apart from "whatever self._dupe_worker points at right now", which
        # can already be a newer scan by the time a cancelled one's finished
        # signal actually arrives (#385 review).
        self._dupe_worker.finished.connect(
            lambda report, w=self._dupe_worker: self._on_install_scan_finished(report, w)
        )
        self._dupe_worker.start()

    def _cancel_install_scan(self):
        worker = getattr(self, "_dupe_worker", None)
        if worker is not None:
            worker.cancel()

    def _on_install_scan_error(self, message: str):
        QMessageBox.warning(
            self,
            tr("config.dupe_scan_failed_title"),
            tr("config.dupe_scan_failed_body", error=message),
        )

    def _on_install_scan_finished(self, report, worker):
        """Tear the worker down, then show or refresh the results dialog.

        Cancel-then-act (re-scan, or close the dialog) leaves a scan whose
        `finished` can arrive after something newer already replaced what it
        was going to touch. Two cases (#385 review):

        * Re-scanning before the cancelled worker's own `finished` arrives
          reassigns `self._dupe_worker` to the new one. Without the identity
          check below, this handler would call `.wait()` on that NEW, still-
          running worker instead of the one that actually just finished --
          and a custom-`run()` QThread ignores `.quit()`, so `.wait()` blocks
          the GUI thread for the whole new scan.
        * Cancel, then close the results dialog, still leaves the cancelled
          worker running. Without the `report.cancelled` check below, its
          late `finished` would build and `.exec()` a brand new modal
          dialog the user already explicitly dismissed.

        `worker` is the specific instance this call's connection was bound
        to (see the `lambda report, w=...` at the connect site), not
        whatever `self._dupe_worker` happens to hold when this runs -- that
        is the whole fix, so testing it needs both to be able to disagree.
        """
        worker.quit()
        worker.wait()  # the worker that just emitted finished() has, by
                        # definition, already returned from run() -- this is
                        # never the wait-on-a-live-thread case above.
        if worker is not self._dupe_worker:
            return

        self._dupe_worker = None
        progress = getattr(self, "_dupe_progress", None)
        if progress is not None:
            progress.close()
            self._dupe_progress = None

        # Back on, unless a running job keeps it locked (#483).
        self._refresh_locked_controls()
        if report is None:
            return  # the error slot already told the user

        dialog = getattr(self, "_dupe_dialog", None)
        if dialog is not None and dialog.isVisible():
            # A deep scan launched from inside the dialog: refresh in place
            # rather than stacking a second window on top of the first.
            dialog.set_report(report)
            return
        if report.cancelled:
            # No dialog open to refresh, and the scan that just finished was
            # explicitly cancelled -- the user asked to stop, so don't pop a
            # fresh results window open after they've already moved on.
            return

        from src.gui.duplicate_install_dialog import DuplicateInstallDialog
        dialog = DuplicateInstallDialog(report, self)
        dialog.install_selected.connect(self._use_install_root)
        dialog.deep_scan_requested.connect(lambda: self._check_other_installs(deep=True))
        self._dupe_dialog = dialog
        dialog.exec()
        self._dupe_dialog = None

    def _use_install_root(self, root: str):
        """Repoint Smart Citizen at *root*, picked from the results dialog.

        Goes through the same field-then-``_save_game_path`` path a manual
        Browse does, so channel-combo refresh, P4K status, and the legacy
        GAME_INSTALL_PATH sync all happen exactly once and in one place.

        A scan that finished during a job (#483) says so and leaves the field
        and the dialog as they are, so the user can pick again once the job
        ends. _save_game_path would refuse anyway, but its failure box blames
        a drive that disconnected, and the field kept the unsaved root.
        """
        if self._data_locations_locked:
            QMessageBox.warning(
                self,
                tr("config.dupe_use_failed_title"),
                tr("extract.locked_while_job_runs"),
            )
            return
        logger.info(f"Switching SC install root to {root!r} from the install check")
        self.game_path_input.setText(os.path.normpath(root))
        if not self._save_game_path():
            # The install picked from the scan results vanished between scan
            # time and click time (unplugged removable drive, dropped share).
            # Closing the dialog anyway would look identical to a successful
            # switch -- exactly the silent no-op this feature exists to catch
            # (#385 review).
            QMessageBox.warning(
                self,
                tr("config.dupe_use_failed_title"),
                tr("config.dupe_use_failed_body", path=root),
            )
            return
        dialog = getattr(self, "_dupe_dialog", None)
        if dialog is not None:
            dialog.accept()

    # ── Smart Citizen data folder ────────────────────────────────────────────

    def _save_data_dir(self):
        """Persist the Smart Citizen data folder override.

        Not while a job runs (#483), the field put back: the field is locked
        then, but change_data_dir_to (the startup OneDrive warning's Move)
        reaches this without it, and a running global.ini extraction would
        write base.ini into the folder being left.

        Nor in a portable, whose data folder is always the one beside the
        program: picking another made an empty folder there, saved a setting
        nothing reads and moved nothing, without a word."""
        current_dir = AppSettings.get_user_data_dir()
        if self._data_locations_locked or build_mode.IS_PORTABLE:
            self.data_dir_input.setText(os.path.normpath(str(current_dir)))
            return
        raw_path = self.data_dir_input.text().strip()
        if raw_path:
            raw_path = os.path.normpath(raw_path)

        try:
            if raw_path:
                target = Path(os.path.expandvars(raw_path)).expanduser().resolve()
                if target.exists() and not target.is_dir():
                    QMessageBox.warning(
                        self,
                        tr("config.invalid_data_folder_title"),
                        tr("config.invalid_data_folder_body", path=target),
                    )
                    self.data_dir_input.setText(str(current_dir))
                    return
                # Warn before committing a OneDrive-managed folder: OneDrive can
                # sync and empty these files, which has caused lost edits (#172).
                from src.utils.onedrive import is_onedrive_path
                if is_onedrive_path(target):
                    proceed = QMessageBox.warning(
                        self,
                        tr("config.onedrive_folder_title"),
                        tr("config.onedrive_folder_body", path=target),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if proceed != QMessageBox.StandardButton.Yes:
                        self.data_dir_input.setText(str(current_dir))
                        return
                target.mkdir(parents=True, exist_ok=True)
                AppSettings.set_user_data_dir(target)
            else:
                AppSettings.set_user_data_dir(None)

            new_dir = AppSettings.get_user_data_dir()
        except OSError as e:
            logger.warning(f"Could not use Smart Citizen data folder {raw_path!r}: {e}")
            QMessageBox.warning(
                self,
                tr("config.invalid_data_folder_title"),
                f"Smart Citizen could not use that data folder:\n{e}",
            )
            self.data_dir_input.setText(str(current_dir))
            return

        self.data_dir_input.setText(os.path.normpath(str(new_dir)))
        self._refresh_locked_controls()
        if new_dir != current_dir:
            logger.info(f"Smart Citizen data folder changed: {current_dir} → {new_dir}")
            self._maybe_migrate_data(current_dir, new_dir)
            self._refresh_p4k_status()
            self.data_dir_changed.emit(str(new_dir))

    def _maybe_migrate_data(self, old_dir, new_dir) -> None:
        """Offer to copy existing data (overrides, backups, cached strings)
        from the previous data folder into the new one, so favourites and
        edits follow the move instead of being left behind (issue #103).
        Copies (never overwrites), so the originals remain as a safety net."""
        try:
            old_path = Path(old_dir)
            if not old_path.exists() or not any(old_path.iterdir()):
                return
        except OSError:
            return
        reply = QMessageBox.question(
            self,
            tr("config.migrate_data_title"),
            tr("config.migrate_data_body", old_dir=old_dir, new_dir=new_dir),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            count = migrate_user_data_dir(old_dir, new_dir, move=True)
            QMessageBox.information(
                self, tr("config.migrate_data_done_title"),
                tr("config.migrate_data_done_body", count=count),
            )
        except Exception as e:  # pragma: no cover - defensive UI guard
            logger.exception(f"Data migration failed: {e}")
            QMessageBox.warning(
                self, tr("config.migrate_data_failed_title"),
                tr("config.migrate_data_failed_body", error=e),
            )

    def change_data_dir_to(self, path: str) -> None:
        """Set the data folder programmatically through the same validated
        save + migrate + reload flow as the text input. Used by the startup
        OneDrive warning's "move to a local folder" action (#172)."""
        self.data_dir_input.setText(os.path.normpath(str(path)))
        self._save_data_dir()

    def _browse_data_dir(self):
        start_dir = self.data_dir_input.text().strip() or str(AppSettings.get_user_data_dir())
        path = QFileDialog.getExistingDirectory(
            self, tr("config.select_data_folder"), start_dir
        )
        if path:
            self.data_dir_input.setText(path)
            self._save_data_dir()

    def _reset_data_dir(self):
        current_dir = AppSettings.get_user_data_dir()
        AppSettings.set_user_data_dir(None)
        new_dir = AppSettings.get_user_data_dir()
        self.data_dir_input.setText(os.path.normpath(str(new_dir)))
        self._refresh_locked_controls()
        if new_dir != current_dir:
            logger.info(f"Smart Citizen data folder reset to default: {new_dir}")
            self._maybe_migrate_data(current_dir, new_dir)
            self._refresh_p4k_status()
            self.data_dir_changed.emit(str(new_dir))

    # ── Smart Sync (#567) ────────────────────────────────────────────────────

    @staticmethod
    def _shown_smart_sync_folder() -> str:
        folder = AppSettings.get_smart_sync_folder()
        return os.path.normpath(folder) if folder else ""

    def _browse_smart_sync_folder(self):
        start_dir = AppSettings.get_smart_sync_folder() or str(Path.home())
        path = QFileDialog.getExistingDirectory(
            self, tr("config.select_smart_sync_folder"), start_dir
        )
        if not path:
            return
        path = os.path.normpath(path)
        if path == os.path.normpath(AppSettings.get_smart_sync_folder() or ""):
            return
        AppSettings.set_smart_sync_folder(path)
        logger.info("Smart Sync folder set to %s", path)
        self.smart_sync_input.setText(path)
        self.set_smart_sync_status("waiting")
        self.smart_sync_folder_changed.emit(path)

    def _turn_smart_sync_off(self):
        if not AppSettings.get_smart_sync_folder():
            return
        AppSettings.set_smart_sync_folder(None)
        logger.info("Smart Sync turned off")
        self.smart_sync_input.setText("")
        self.set_smart_sync_status()
        self.smart_sync_folder_changed.emit("")

    def set_smart_sync_status(self, state: str = "", **values) -> None:
        """Show how the last sync went: "waiting", "ok" (``time``, ``count``)
        or "failed" (``error``); anything else reads as on or off from the
        saved folder."""
        self._smart_sync_state = state
        self._smart_sync_values = values
        if state == "waiting":
            text = tr("config.smart_sync_status_waiting")
        elif state == "ok":
            text = tr("config.smart_sync_status_ok", **values)
        elif state == "failed":
            text = tr("config.smart_sync_status_failed", **values)
        elif AppSettings.get_smart_sync_folder():
            text = tr("config.smart_sync_status_waiting")
        else:
            text = tr("config.smart_sync_status_off")
        self._smart_sync_about_label.setText(tr("config.smart_sync_about"))
        self._smart_sync_status_label.setText(text)
        self._smart_sync_off_btn.setEnabled(bool(AppSettings.get_smart_sync_folder()))

    # ── DataForge cache folder ───────────────────────────────────────────────
    # The cache path is independent of the app-data path so users can target
    # a fast local SSD for the 1.2 GB DataForge tree without disturbing their
    # user.ini / sources. Changing the path requires a re-extraction (the
    # old cache contents aren't migrated — moving ~31k tiny files is slower
    # than letting unforge rebuild from Data.p4k), so the user gets a
    # 3-button prompt: Re-extract + delete old / Re-extract + keep old /
    # Cancel. Cancel reverts the input to the previous value, and so does a
    # folder whose cache folder cannot be made, with one box saying why
    # (#494).

    def _maybe_apply_cache_change(self, new_override: "str | None") -> bool:
        """Common path for set/browse/reset.

        Returns ``True`` when the new override was accepted (the caller
        should refresh the input field) and ``False`` when the user
        cancelled the migration dialog (caller should revert the input).
        Raises ``OSError`` when the new cache folder cannot be made, with
        the previous override restored (#494).
        """
        old_base = AppSettings.get_dataforge_cache_base()
        # Only read, never made (#494): a saved folder Windows refuses, or
        # one on a drive that is gone, must not stop the user moving off it.
        old_leaf = AppSettings.get_dataforge_cache_leaf()
        # Stash + temporarily apply the prospective override so the resolved
        # base picks up env-var expansion + resolve() in the same code path
        # production uses. Revert if the user cancels, or if the new cache
        # folder cannot be made.
        prev_override = AppSettings.get_cache_dir_override()
        AppSettings.set_cache_dir(new_override)
        try:
            new_base = AppSettings.get_dataforge_cache_base()
            # Made here: the user just picked this folder for the re-extract.
            new_leaf = AppSettings.get_dataforge_cache_dir()
        except OSError:
            # Reverted as Cancel reverts it, so a folder Windows refused, or
            # one on a drive that is gone, is never left saved behind a box
            # saying the cache folder was not changed (#494).
            AppSettings.set_cache_dir(prev_override or None)
            raise

        if new_base == old_base:
            # No-op change (e.g. user typed the same path they had). The
            # mkdir inside get_dataforge_cache_dir is harmless.
            return True

        # Only prompt when the old cache actually has extracted content.
        # The ``.p4k_mtime`` stamp is written by pak_extractor.py once an
        # extraction succeeds, so its presence is the cheapest "is this a
        # populated cache" probe (avoids walking ~31k files).
        from src.utils.pak_extractor import P4K_MTIME_STAMP
        old_has_content = (old_leaf / P4K_MTIME_STAMP).exists()
        if not old_has_content:
            logger.info(
                f"DataForge cache base changed: {old_base} → {new_base} "
                f"(old leaf empty; no migration prompt)"
            )
            self.cache_dir_changed.emit(str(new_leaf))
            return True

        # The shipped behavior is: never silently move ~1.2 GB. We ask the
        # user up-front whether to also clean up the orphan, and only the
        # cleanup is deferred (after re-extraction completes). The
        # re-extraction itself is triggered immediately via the signal so
        # the user can fire it off and walk away.
        prompt = QMessageBox(self)
        prompt.setWindowTitle(tr("config.dataforge_cache_changed_title"))
        prompt.setIcon(QMessageBox.Icon.Question)
        prompt.setText(tr("config.dataforge_cache_changed_body"))
        prompt.setInformativeText(tr("config.dataforge_cache_old_new", old=old_leaf, new=new_leaf))
        delete_btn = prompt.addButton(tr("config.re_extract_delete_old"), QMessageBox.ButtonRole.AcceptRole)
        keep_btn = prompt.addButton(tr("config.re_extract_keep_old"), QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = prompt.addButton(QMessageBox.StandardButton.Cancel)
        prompt.setDefaultButton(keep_btn)
        prompt.exec()
        clicked = prompt.clickedButton()

        if clicked is cancel_btn:
            AppSettings.set_cache_dir(prev_override or None)
            return False

        if clicked is delete_btn:
            # MainWindow drains this after the next successful re-extract.
            AppSettings.set_pending_cache_cleanup(old_leaf)
            logger.info(
                f"DataForge cache path changed; queued old cache for cleanup "
                f"after re-extraction: {old_leaf}"
            )
        else:
            # Re-extract + keep old: don't queue cleanup. The orphan stays
            # until the user removes it manually.
            AppSettings.set_pending_cache_cleanup(None)
            logger.info(
                f"DataForge cache path changed; old cache retained at {old_leaf}"
            )

        self.cache_dir_changed.emit(str(new_leaf))
        return True

    def _cache_dir_edited(self) -> None:
        """The cache folder field's editingFinished: save only a folder the
        user typed (#494). Qt also sends it when the field loses focus after
        a setText nobody typed, and the field is filled that way when the
        tab is built and after every box. Saving then tried the saved folder
        again, so with a saved folder that cannot be used, a click into the
        field and out again, or a click away after a failed change, opened a
        box about a change nobody asked for. setText clears isModified() and
        typing sets it. Enter with nothing typed does nothing either: there
        is no change to make, and hasFocus() cannot tell Enter apart, because
        a menu that opens while the field has the focus sends the same
        signal with hasFocus() still true. The saved folder typed again is a
        change and gets its box, and Browse calls _save_cache_dir itself."""
        if self.cache_dir_input.isModified():
            self._save_cache_dir()

    def _save_cache_dir(self):
        raw_path = self.cache_dir_input.text().strip()
        if raw_path:
            raw_path = os.path.normpath(raw_path)

        # The folder a failure names: the one typed or picked (resolved
        # below), or the default for a cleared field (#494).
        folder = raw_path or AppSettings.get_default_dataforge_cache_base()
        try:
            if raw_path:
                target = Path(os.path.expandvars(raw_path)).expanduser().resolve()
                folder = target
                if target.exists() and not target.is_dir():
                    QMessageBox.warning(
                        self,
                        tr("config.invalid_cache_folder_title"),
                        tr("config.cache_folder_is_file", folder=os.path.normpath(str(target))),
                    )
                    self._show_saved_cache_dir()
                    return
                target.mkdir(parents=True, exist_ok=True)
                accepted = self._maybe_apply_cache_change(str(target))
            else:
                accepted = self._maybe_apply_cache_change(None)
        except OSError as e:
            self._report_cache_folder_error(folder, e)
            return

        # Always re-read AppSettings on exit — the user may have cancelled,
        # in which case the override is restored to its previous value.
        self._show_saved_cache_dir()
        if accepted:
            self._refresh_p4k_status()
            self._refresh_locked_controls()

    def _show_saved_cache_dir(self) -> None:
        """Show the cache folder that is saved now in the field."""
        self.cache_dir_input.setText(
            os.path.normpath(str(AppSettings.get_dataforge_cache_base()))
        )

    def _report_cache_folder_error(self, folder: "Path | str", error: OSError) -> None:
        """One box saying why a cache folder change did not happen (#494).
        Windows refused to make the cache folder in *folder* (its
        permissions, Controlled folder access), could not reach it (a drive
        that is gone or not ready), or rejected it for another reason (a
        name it does not take, a path through a file), which the box gives
        in Windows' own words. The error is read as the start of an
        extraction reads it (``cache_folder_failure``). The change was
        undone, so the field goes back to the folder that is saved. The
        Windows error is logged at WARNING: an ERROR record would open a
        second box."""
        folder = os.path.normpath(str(folder))
        logger.warning(f"Could not use DataForge cache folder {folder}: {error}")
        failure = cache_folder_failure(error)
        if failure == CACHE_FOLDER_REFUSED:
            # Not the advice to choose another cache folder: the user is
            # doing that right now.
            message = (tr("config.cache_folder_refused", folder=folder) + "\n\n"
                       + tr("extract.folder_refused_fix"))
        elif failure == CACHE_FOLDER_UNREACHABLE:
            message = tr("config.cache_folder_unreachable", folder=folder)
        else:
            message = tr("config.cache_folder_unusable", folder=folder,
                         reason=windows_reason(error))
        QMessageBox.warning(self, tr("config.invalid_cache_folder_title"), message)
        self._show_saved_cache_dir()

    def _browse_cache_dir(self):
        start_dir = (
            self.cache_dir_input.text().strip()
            or str(AppSettings.get_dataforge_cache_base())
        )
        path = QFileDialog.getExistingDirectory(
            self, tr("config.select_cache_folder"), start_dir
        )
        if path:
            self.cache_dir_input.setText(path)
            self._save_cache_dir()

    def _reset_cache_dir(self):
        try:
            accepted = self._maybe_apply_cache_change(None)
        except OSError as e:
            self._report_cache_folder_error(AppSettings.get_default_dataforge_cache_base(), e)
            return
        self._show_saved_cache_dir()
        if accepted:
            self._refresh_p4k_status()
            self._refresh_locked_controls()

    # ── Channel selector ─────────────────────────────────────────────────────

    def _populate_channel_combo(self):
        """Rebuild the channel combo, marking channels without a Data.p4k
        under the configured root as disabled.

        Signals are blocked while we mutate so an index change triggered by
        ``setCurrentIndex`` doesn't fire our ``currentIndexChanged`` slot,
        which would double-fire the channel-change reload logic.
        """
        if not hasattr(self, "channel_combo"):
            return
        blocker = self.channel_combo.blockSignals(True)
        try:
            self.channel_combo.clear()
            self._channels_shown = self._installed_channels()
            root, active, available_lookup = self._channels_shown
            active_index = 0
            for i, channel in enumerate(AppSettings.AVAILABLE_CHANNELS):
                self.channel_combo.addItem(channel, userData=channel)
                is_available = channel in available_lookup
                # Qt combo-item disable: set Qt.ItemFlag.NoItemFlags on the
                # item via the model, then a tooltip explains why.
                item = self.channel_combo.model().item(i)
                if item is not None and not is_available and root:
                    from PyQt6.QtCore import Qt
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                    item.setToolTip(tr(
                        "config.channel_not_installed_tooltip",
                        channel=channel, path=str(Path(root) / channel / "Data.p4k"),
                    ))
                if channel == active:
                    active_index = i
            self.channel_combo.setCurrentIndex(active_index)

            self._missing_channel = active if root and active not in available_lookup else ""
            self._show_channel_hint()
        finally:
            self.channel_combo.blockSignals(blocker)

    @staticmethod
    def _installed_channels() -> tuple:
        """What the channel list shows: the game folder, the active channel
        and the channels installed there."""
        root = AppSettings.get_sc_install_root()
        return (root, AppSettings.get_active_channel(),
                tuple(AppSettings.get_available_channels()) if root else ())

    def _show_channel_hint(self) -> None:
        """The line about the channel. While the stored one is not installed
        it says so instead, so the user knows why things might not work."""
        missing = self._missing_channel
        self._channel_hint_label.setText(
            tr("config.channel_not_installed_hint", channel=missing) if missing
            else tr("config.channel_about"))
        self._channel_hint_label.setStyleSheet(
            "font-size: 12px;"
            + (f" color: {shade(WARNING_COLOR, self.palette())};" if missing else ""))

    def _on_channel_changed(self, index: int):
        """Persist the new active channel and notify the main window."""
        if index < 0:
            return
        channel = self.channel_combo.itemData(index)
        if not channel or channel == AppSettings.get_active_channel():
            return
        # Reject selection of disabled (not-installed) items defensively —
        # Qt normally prevents this, but some desktop environments can
        # still produce a currentIndexChanged here if the model's item
        # flags were bypassed.
        item = self.channel_combo.model().item(index)
        if item is not None:
            from PyQt6.QtCore import Qt
            if not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
                QMessageBox.warning(
                    self, tr("config.channel_not_installed_title"),
                    tr("config.channel_not_installed_body", channel=channel),
                )
                # Revert the combo to the active channel.
                self._populate_channel_combo()
                return
        logger.info(f"Active channel switching: {AppSettings.get_active_channel()} → {channel}")
        AppSettings.set_active_channel(channel)  # also syncs legacy GAME_INSTALL_PATH
        self._refresh_p4k_status()
        self.channel_changed.emit(channel)

    # ── Language selector ────────────────────────────────────────────────────

    def _populate_language_combo(self):
        """Rebuild the language combo from the bundled languages/ directory."""
        if not hasattr(self, "language_combo"):
            return
        blocker = self.language_combo.blockSignals(True)
        try:
            self.language_combo.clear()
            for lang in AppSettings.get_available_languages():
                label = _LANGUAGE_COMBO_LABEL_OVERRIDES.get(
                    lang, lang.replace("_", " ").title()
                )
                self.language_combo.addItem(label, userData=lang)
            current = AppSettings.get_selected_language()
            idx = self.language_combo.findData(current)
            if idx < 0:
                # The persisted language is no longer offered (e.g. an
                # untranslated stub that is now hidden). Fall back to the
                # default so the combo and the stored setting stay in sync.
                AppSettings.set_selected_language(AppSettings.DEFAULT_LANGUAGE)
                idx = self.language_combo.findData(AppSettings.DEFAULT_LANGUAGE)
            if idx >= 0:
                self.language_combo.setCurrentIndex(idx)
        finally:
            self.language_combo.blockSignals(blocker)

    def _on_language_changed(self, index: int):
        """Persist the new language and notify the main window."""
        if index < 0:
            return
        language = self.language_combo.itemData(index)
        if not language or language == AppSettings.get_selected_language():
            return
        AppSettings.set_selected_language(language)
        logger.info(f"Language changed to: {language}")
        self.language_changed.emit(language)

    def _open_language_source_dialog(self):
        """Open the Map Language File dialog to edit per-language base.ini URLs."""
        dialog = LanguageSourceDialog(self)
        dialog.language_source_changed.connect(self.language_source_changed)
        dialog.exec()

    # ── P4K status ───────────────────────────────────────────────────────────

    def _look_at_the_game_again(self) -> None:
        """Read the game files again, each time the tab shows and its window
        comes back to the front: the game can be installed, patched or
        unplugged while the app is open. A card that had found no Data.p4k
        used to keep its Extract button away until a restart.

        The channel list is made again only when it is out of date, because
        a box closing in the middle of a channel switch brings the window to
        the front too. With no game folder known nothing is read: finding one
        searches every drive, and the card has a button for that."""
        if not self.game_path_input.text().strip():
            return
        try:
            if self._installed_channels() != self._channels_shown:
                self._populate_channel_combo()
                # The folder itself changed (a settings backup brought in).
                # What the user is typing stays.
                root = self._channels_shown[0]
                if root and not self.game_path_input.isModified():
                    self.game_path_input.setText(os.path.normpath(root))
            self._refresh_p4k_status()
        except OSError as e:
            # The data folder is out of reach for a moment, such as Documents
            # on a share that is offline. The card stays as it was.
            logger.warning("Could not look at the game files again: %s", e)

    def _refresh_p4k_status(self):
        """Read how the game files stand, and show it on the card."""
        p4k_path = AppSettings.get_p4k_path()
        base_ini = AppSettings.get_cache_dir() / 'base.ini'
        needs_update = False
        self._p4k_found = p4k_path.exists()

        if self._p4k_found:
            if base_ini.exists():
                try:
                    last_str = datetime.fromtimestamp(
                        base_ini.stat().st_mtime
                    ).strftime("%Y-%m-%d %H:%M")
                except Exception:
                    last_str = "unknown"
                # The same rule as the startup prompt, and the same words: Data.p4k's
                # size, not the modified time a game launch moves (#522).
                needs_update = not base_ini_is_fresh(p4k_path, base_ini)
                self._p4k_status_label.setText(
                    tr("config.p4k_status_newer") if needs_update
                    else tr("config.p4k_status_found_with_base", date=last_str)
                )
            else:
                self._p4k_status_label.setText(tr("config.p4k_status_found_no_base"))
                needs_update = True
        elif AppSettings.get_game_install_path():
            self._p4k_status_label.setText(tr("config.p4k_status_not_found", path=p4k_path))
        else:
            self._p4k_status_label.setText(tr("config.p4k_status_no_path"))

        self._set_extract_btn_needs_update(needs_update)

    def _set_extract_btn_needs_update(self, needs_update: bool) -> None:
        """Light the card's Extract button when base.ini has never been
        extracted or Data.p4k has changed since (``base_ini_is_fresh``): a
        nudge, not a gate. Unlike Generate Enhancements/Apply Enhancements,
        staleness never disables this button: users may legitimately want to
        re-extract even when nothing looks stale (e.g. after manually clearing
        part of the cache). Only a running job locks it (#483), and it then
        dims."""
        self._needs_extract = needs_update
        self._show_card()

    # ── Updates ──────────────────────────────────────────────────────────────

    def set_update_status(self, text: str) -> None:
        """Write a short status string next to the 'Check for Updates' button.

        MainWindow calls this from its app-update signal handlers so the
        result ("Up to date", "v0.9.4 available", "Check failed") sits
        inline with the button without this tab needing to know about
        the worker.
        """
        self._update_status_label.setText(text)

    def set_check_updates_enabled(self, enabled: bool) -> None:
        """Toggle the 'Check for Updates' button — disable while a check runs.
        A running job keeps it locked as well (#483)."""
        self._update_check_running = not enabled
        self._refresh_locked_controls()

    def _job_locked_controls(self) -> list:
        """What a running extraction or generation depends on (#483): the
        game, data and cache folders, the channel and the language it started
        with, the global.ini extraction (one job at a time), and Import
        Settings, whose restart would start a new copy beside this one. The
        install scan's buttons and Check for Updates are handled with their
        own busy state in _refresh_locked_controls."""
        return [
            self.game_path_input, self._game_browse_btn, self._card_browse_btn,
            self.channel_combo,
            self.language_combo, self._map_lang_btn,
            self.data_dir_input, self._data_browse_btn, self._data_reset_btn,
            self.cache_dir_input, self._cache_browse_btn, self._cache_reset_btn,
            self._extract_btn,
            self._import_settings_btn,
        ]

    def set_data_locations_locked(self, locked: bool, reason: str = "") -> None:
        """Lock or unlock what a running job depends on, and say why (#483).
        MainWindow._refresh_job_lock calls this whenever a job starts or ends,
        whether its progress dialog is shown or not."""
        self._data_locations_locked = locked
        self._job_lock_label.setText(reason)
        self._show_card()
        self._refresh_locked_controls()

    def _refresh_folder_controls(self) -> None:
        """Grey out what would change nothing: the Reset of a folder that is
        the default one already, and the app data folder of a portable, which
        is always the one beside the program."""
        movable = not build_mode.IS_PORTABLE
        self.data_dir_input.setEnabled(movable)
        self._data_browse_btn.setEnabled(movable)
        self._data_reset_btn.setEnabled(movable and self._is_another_folder(
            AppSettings.get_user_data_dir_override(), AppSettings.get_default_user_data_dir()))
        self._cache_reset_btn.setEnabled(self._is_another_folder(
            AppSettings.get_cache_dir_override(), AppSettings.get_default_dataforge_cache_base()))

    @staticmethod
    def _is_another_folder(saved: str, default: Path) -> bool:
        """Whether the folder saved as the user's choice ("" for none) is not
        the default one. The saved one counts, not the one in use: with it on
        a drive that is gone the app uses the default, and Reset is how to
        stop it looking for the other. By name alone, with no look at the
        disk: the default can be on a share that is offline, which may be why
        the user chose another."""
        return bool(saved) and not same_path(
            Path(os.path.expandvars(saved)).expanduser(), default)

    def _refresh_locked_controls(self) -> None:
        """Apply the job lock and the scan's and update check's own busy states."""
        locked = self._data_locations_locked
        for widget in self._job_locked_controls():
            widget.setEnabled(not locked)
        if not locked:
            self._refresh_folder_controls()
        for button in (self._dupe_check_btn, self._card_check_btn):
            button.setEnabled(not locked and getattr(self, "_dupe_worker", None) is None)
        self._check_updates_btn.setEnabled(not locked and not self._update_check_running)

    # ── Preview ──────────────────────────────────────────────────────────────

    def _on_preview_clicked(self):
        """Preview Apply: let MainWindow save the category ticks pending on
        the Enhancements tab first (preview_starting), as Apply Enhancements
        saves them (#532), so the preview shows what Apply would write."""
        self.preview_starting.emit()
        self.preview_merge()

    def preview_merge(self):
        """Show a dry-run summary of what Apply Enhancements would write.

        Mirrors the post-Apply success dialog so the preview reads as
        a "what will I get" forecast: per-source key counts, with the
        Smart Citizen Enhancements row broken down by category, plus
        a status (Modified / Enhanced / Unmodified / New) tally.
        """
        try:
            from src.parser.ini_parser import (
                count_enhancement_categories, load_source_files, load_sources_from_settings,
                strip_unwritten_new_keys,
            )

            sources_dict, hierarchy, enhancements_key_categories = load_sources_from_settings()

            if not sources_dict:
                QMessageBox.warning(self, tr("dialogs.warning_title"), tr("config.no_sources_warning"))
                return

            # The map keeps this breakdown in step with the Apply dialog (#399):
            # by key prefix alone, medical consumables would read as Gear.
            entries = load_source_files(
                sources_dict, hierarchy,
                enhancements_key_categories=enhancements_key_categories,
            )

            # Count contributions per source. The merge engine overlays later
            # sources on top of earlier ones, with user.ini always winning —
            # so a key the user has overridden is contributed by the user
            # source, even though entry.source_file still records its
            # original baseline source. Without this, the User row in the
            # preview always reads 0 unless the user added a brand-new key.
            from src.utils.settings import AppSettings as _AS
            source_counts: dict[str, int] = {}
            # Only what Apply writes is counted: the New strings it leaves out
            # (the discovered items while Include discovered items is off) go
            # by the rule Apply itself uses, from the rows and from the
            # sources.
            new_keys = strip_unwritten_new_keys(
                sources_dict, {e.key: e.custom_value for e in entries if e.custom_value},
                _AS.get_include_new_lines(),
            )
            stock = sources_dict.get(_AS.SOURCE_GLOBAL, {})
            entries = [e for e in entries if e.key in stock or e.key in new_keys]
            # The Enhancements row and its category list are not counted per
            # winning source. They come from the one function the Apply dialog
            # uses, over the same enhancements source, so the two totals
            # cannot drift apart (#443). An overridden enhancement key
            # therefore counts here and under User, as it does in the Apply
            # dialog.
            enhancement_categories = count_enhancement_categories(
                sources_dict, enhancements_key_categories
            )
            for entry in entries:
                contributing = _AS.SOURCE_USER if entry.custom_value else entry.source_file
                source_counts[contributing] = source_counts.get(contributing, 0) + 1
            source_counts[_AS.SOURCE_ENHANCEMENTS] = sum(enhancement_categories.values())

            # Filter out zero-key entries before displaying — leftover
            # `contracts` / `components` / `commodities` / `gear` source
            # entries from pre-0.7.0 registry state can linger in the
            # hierarchy even after `migrate_remove_retired_url_sources`
            # ran, because that migrator only prunes URL-backed paths.
            # Their content has been folded into the general
            # enhancements pipeline, so showing them as "X (0 keys)"
            # is just visual noise. Renumber remaining entries so the
            # list reads 1, 2, 3, ... without gaps.
            text = tr("config.preview_header")
            visible_index = 0
            for name in hierarchy:
                count = source_counts.get(name, 0)
                if count == 0:
                    continue
                visible_index += 1
                if name == _AS.SOURCE_ENHANCEMENTS:
                    text += f"  {visible_index}. Smart Citizen Enhancements ({count:,} keys total):\n"
                    if enhancement_categories:
                        for cat, ccount in enhancement_categories.most_common():
                            text += f"       {cat}: {ccount:,}\n"
                else:
                    text += f"  {visible_index}. {name.capitalize()} ({count:,} keys)\n"

            text += tr("config.preview_total", count=len(entries))
            status_counts: dict[str, int] = {}
            for entry in entries:
                status_counts[entry.status] = status_counts.get(entry.status, 0) + 1
            # Sort descending by count so the largest bucket leads —
            # consistent with the Apply dialog's most_common() ordering.
            for status, count in sorted(status_counts.items(), key=lambda kv: -kv[1]):
                text += f"  {status}: {count:,}\n"

            QMessageBox.information(self, tr("config.preview_title"), text)

        except Exception as e:
            logger.exception(f"Error previewing merge: {e}")
            QMessageBox.critical(self, tr("dialogs.error_title"), tr("config.preview_merge_failed", error=e))


class LanguageSourceDialog(QDialog):
    """Edit per-language override URLs for the base.ini (global.ini) download.

    One row per non-English language Smart Citizen knows about (the bundled
    languages/sources.json keys, plus any language that already has an
    override). The URL a user enters here wins over the bundled map; switching
    to that language downloads it and uses it as the base strings (issue #30).
    """

    # Emitted after Save when the currently-selected language's own override
    # changed, so MainWindow can repoint its source immediately (#409 follow-up)
    # instead of waiting for the next language switch.
    language_source_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("config.map_language_title"))
        self.setMinimumWidth(560)
        from src.utils.settings import _bundled_language_sources

        layout = QVBoxLayout(self)
        info = QLabel(tr("config.map_language_desc"))
        info.setWordWrap(True)
        info.setProperty("role", "secondary")
        layout.addWidget(info)

        # Only languages the user can actually switch to — the same filter the
        # language selector uses (excludes untranslated stubs like Spanish).
        # Mapping a base.ini URL for a language you can't select is pointless.
        bundled = _bundled_language_sources()
        langs = [
            lang for lang in AppSettings.get_available_languages()
            if lang != AppSettings.DEFAULT_LANGUAGE
        ]

        self._inputs: dict[str, QLineEdit] = {}
        self._original_overrides: dict[str, str] = {}
        grid = QGridLayout()
        for row, lang in enumerate(sorted(langs)):
            label = QLabel(_LANGUAGE_COMBO_LABEL_OVERRIDES.get(
                lang, lang.replace("_", " ").title()
            ))
            original = AppSettings.get_language_source_override(lang)
            edit = QLineEdit(original)
            edit.setPlaceholderText(
                bundled.get(lang, "") or tr("config.language_source_placeholder")
            )
            browse_btn = QPushButton(tr("config.browse_btn"))
            browse_btn.clicked.connect(lambda checked=False, e=edit: self._browse_for_local_file(e))
            grid.addWidget(label, row, 0)
            grid.addWidget(edit, row, 1)
            grid.addWidget(browse_btn, row, 2)
            self._inputs[lang] = edit
            self._original_overrides[lang] = original
        layout.addLayout(grid)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_for_local_file(self, edit: QLineEdit) -> None:
        """Pick a local global.ini to map (#367): for a language whose
        community source can't be redistributed (e.g. Korean), the user
        already has their own file on disk from that community's own
        installer and just needs to point Smart Citizen at it."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("import_flow.select_ini_file_title"), "",
            tr("import_flow.ini_file_filter"),
        )
        if path:
            edit.setText(path)

    def _save(self):
        # Refuse a local path that resolves to the very file "Apply to Game"
        # writes for that language (#409 follow-up). Korean's only known-good
        # source is the player's own already-installed community patch, which
        # usually sits at exactly that path — mapping it there would feed
        # Smart Citizen's own merged output back in as the "source" on the
        # next apply, double-stacking every enhancement.
        blocked_langs = []
        for lang, edit in self._inputs.items():
            new_value = edit.text().strip()
            if not new_value or new_value.startswith(("http://", "https://")):
                continue
            if AppSettings.is_local_source_same_as_apply_target(new_value, lang):
                blocked_langs.append(lang)
        if blocked_langs:
            names = ", ".join(lang.replace("_", " ").title() for lang in blocked_langs)
            QMessageBox.warning(
                self, tr("config.map_language_title"),
                tr("config.map_language_overwrite_warning", languages=names),
            )
            return

        current_language = AppSettings.get_selected_language()
        current_language_source_changed = False
        for lang, edit in self._inputs.items():
            new_value = edit.text().strip()
            if lang == current_language and new_value != self._original_overrides.get(lang, ""):
                current_language_source_changed = True
            AppSettings.set_language_source_override(lang, new_value)
        logger.info("Saved language base.ini URL overrides")
        if current_language_source_changed:
            self.language_source_changed.emit(current_language)
        self.accept()
