"""リーグ・トーナメントの当日追加に共通する参加者入力。"""
from ..constants import PARTICIPANT_ORGANIZATION_INPUT_CODES
from ..form_defs.setup import ParticipantForm
from ..models import Participant
from ..services.day_addition import addition_organization_values


class DayAdditionParticipantForm(ParticipantForm):
    def __init__(self, *args, stage, **kwargs):
        super().__init__(*args, tournament=stage.category.tournament,
                         instance=Participant(category=stage.category), **kwargs)
        self.fields.pop("entry_code")
        self.fields.pop("display_order")
        self.fields["player2_name"].required = False
        for player in (1, 2):
            self.fields[f"player{player}_name"].label = "氏名"
            self.fields[f"original_player{player}_short_name"].label = "短縮名"
            self.fields[f"player{player}_org1"].label = "所属"
            self.fields[f"player{player}_org2"].label = "所属の短縮名"

    @property
    def organization_display_fields(self):
        values = addition_organization_values(self)
        return [{"label": f"選手{player[-1]} {self.fields[f'{player}_{code}'].label}", "value": value}
                for player, codes in values.items() for code, value in codes.items() if value]

    @property
    def player_rows(self):
        return [[self[f"player{player}_name"], self[f"original_player{player}_short_name"],
                 *[self[f"player{player}_{code}"] for code in PARTICIPANT_ORGANIZATION_INPUT_CODES]]
                for player in (1, 2)]

    @property
    def addition_destination(self):
        return self[self.destination_field_name]
