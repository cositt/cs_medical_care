from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .administration_utils import format_float_time


class MedicalTreatmentLine(models.Model):
    _name = "cs.medical.treatment.line"
    _description = "Línea de tratamiento"
    _order = "sequence, id"
    _rec_name = "description"

    treatment_id = fields.Many2one(
        "cs.medical.treatment",
        string="Tratamiento",
        required=True,
        ondelete="cascade",
        index=True,
    )
    sequence = fields.Integer(default=10)
    description = fields.Char(string="Descripción / indicación", required=True)
    dose = fields.Char(string="Dosis / cantidad")
    frequency = fields.Char(string="Pauta / frecuencia")
    route = fields.Selection(
        [
            ("oral", "Oral"),
            ("intramuscular", "Intramuscular"),
            ("intravenosa", "Intravenosa"),
            ("subcutanea", "Subcutánea"),
            ("topica", "Tópica"),
            ("inhalada", "Inhalada"),
            ("otra", "Otra"),
        ],
        string="Vía",
    )
    notes = fields.Text(string="Observaciones")
    end_date = fields.Date(
        string="Fecha de fin", copy=False,
        help="La rellena enfermería cuando se retira el medicamento. Pasada esta fecha la línea deja de "
             "salir en la hoja de administración y en el tratamiento activo, pero se conserva en el historial.",
    )
    start_date = fields.Date(
        related="treatment_id.start_date", store=True, string="Inicio",
        help="Fecha de inicio del tratamiento al que pertenece la línea.",
    )
    history_status = fields.Selection(
        [("active", "Activa"), ("withdrawn", "Retirada")],
        string="Situación", compute="_compute_history_status",
    )
    time_ids = fields.One2many(
        "cs.medical.treatment.line.time", "line_id", string="Horas de toma",
        help="Horas del día a las que se da el medicamento. Con ellas se generan cada día las "
             "tomas de la hoja de administración.",
    )
    time_summary = fields.Char(string="Horas", compute="_compute_time_summary")
    # Stored copies so the monitors, who cannot read the treatment, can still be filtered by them.
    resident_id = fields.Many2one(
        "cs.resident", related="treatment_id.resident_id", store=True, index=True, string="Residente",
    )
    treatment_state = fields.Selection(
        related="treatment_id.state", store=True, string="Estado del tratamiento",
    )
    is_prn = fields.Boolean(
        string="Si precisa (PRN)",
        help="Medicación que no se da a una hora fija sino cuando hace falta. No genera tomas en la hoja diaria.",
    )
    prn_max_doses = fields.Integer(
        string="Máx. tomas al día", help="0 = sin máximo. Si se supera, se avisa al equipo médico.",
    )
    prn_indication = fields.Char(string="Motivo / cuándo darlo")
    prn_monitor_allowed = fields.Boolean(
        string="Lo pueden dar las monitoras",
        help="Si está marcado, las monitoras ven esta pauta y pueden registrar su administración.",
    )

    @api.model
    def _current_domain(self, day):
        """Lines still in force on ``day``: no end date, or an end date not before that day."""
        return ['|', ('end_date', '=', False), ('end_date', '>=', day)]

    def _history_status(self, day):
        """'withdrawn' once the end date is before ``day``; otherwise 'active'."""
        self.ensure_one()
        return "withdrawn" if self.end_date and self.end_date < day else "active"

    @api.depends("end_date")
    def _compute_history_status(self):
        today = fields.Date.context_today(self)
        for line in self:
            line.history_status = line._history_status(today)

    @api.constrains("end_date", "treatment_id")
    def _check_end_date(self):
        for line in self:
            start = line.treatment_id.start_date
            if line.end_date and start and line.end_date < start:
                raise ValidationError(_("La fecha de fin de «%s» no puede ser anterior al inicio del tratamiento.", line.description))

    @api.constrains("is_prn", "prn_monitor_allowed", "prn_max_doses")
    def _check_prn(self):
        for line in self:
            if line.prn_monitor_allowed and not line.is_prn:
                raise ValidationError(_("Solo una medicación «si precisa» puede marcarse como dable por las monitoras."))
            if line.prn_max_doses < 0:
                raise ValidationError(_("El máximo de tomas al día no puede ser negativo."))

    @api.depends("time_ids.time")
    def _compute_time_summary(self):
        for line in self:
            line.time_summary = ", ".join(
                format_float_time(t.time) for t in line.time_ids.sorted("time")
            )
