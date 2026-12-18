"""Form definitions grouped by operational area.

core.forms is kept as the public compatibility import path. New form classes
should live in one of these focused modules so manual setup, CSV import,
result search, schedule operation, and tournament maintenance can grow without
turning a single forms.py file back into a mixed bucket.
"""

from .account import InitialPasswordChangeForm
from .csv import CSVUploadForm
from .fields import LeagueEntryChoiceField, TournamentEntryChoiceField
from .league import ExtraRoundRobinMatchForm, LeagueEntryEditForm
from .reception import ReceptionMatchSearchForm
from .schedule import (
    ScheduleBlockSettingsForm,
)
from .setup import (
    CategoryForm,
    CategoryOrderForm,
    DayPlayerChangeForm,
    GroupOrderForm,
    ParticipantForm,
    StageEditForm,
    StageForm,
    StageSlotSetupForm,
    TournamentBasicInfoForm,
    TournamentCloneForm,
    TournamentCreateForm,
    TournamentReviveForm,
    TournamentSettingsForm,
)
from .tournament import (
    BracketGenerateForm,
    TOURNAMENT_SCORE_COLOR_DEFAULT,
    TOURNAMENT_SCORE_COLOR_PRESETS,
    TournamentBracketForm,
    TournamentEntryEditForm,
    TournamentMatchEditForm,
)

__all__ = [
    "BracketGenerateForm",
    "CSVUploadForm",
    "CategoryForm",
    "CategoryOrderForm",
    "DayPlayerChangeForm",
    "ExtraRoundRobinMatchForm",
    "GroupOrderForm",
    "InitialPasswordChangeForm",
    "LeagueEntryChoiceField",
    "LeagueEntryEditForm",
    "ParticipantForm",
    "ReceptionMatchSearchForm",
    "ScheduleBlockSettingsForm",
    "StageEditForm",
    "StageForm",
    "StageSlotSetupForm",
    "TOURNAMENT_SCORE_COLOR_DEFAULT",
    "TOURNAMENT_SCORE_COLOR_PRESETS",
    "TournamentBracketForm",
    "TournamentBasicInfoForm",
    "TournamentCloneForm",
    "TournamentCreateForm",
    "TournamentReviveForm",
    "TournamentEntryChoiceField",
    "TournamentEntryEditForm",
    "TournamentMatchEditForm",
    "TournamentSettingsForm",
]
