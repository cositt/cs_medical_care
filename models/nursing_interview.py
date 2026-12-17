from odoo import fields, models


class NursingInterview(models.Model):
    """Admission interview filled by nursing (Ronda Salud, 16-12-2026).

    One per resident, kept on the resident form. Nursing writes it, the rest of the
    team reads and prints it; psychology reads the history and consumption data from
    here instead of asking for them again."""

    _name = "cs.nursing.interview"
    _description = "Entrevista de ingreso (enfermería)"
    _inherit = ["mail.thread"]
    _rec_name = "resident_id"

    resident_id = fields.Many2one(
        "cs.resident", string="Residente", required=True, index=True, ondelete="cascade", tracking=True,
    )
    voluntary = fields.Selection(
        [("si", "Sí"), ("no", "No")], string="Ingreso voluntario", tracking=True,
    )
    personal_history = fields.Text(string="Antecedentes personales", tracking=True)
    addictions = fields.Text(string="Adicciones", tracking=True)
    consumption_start = fields.Date(string="Fecha de inicio del consumo", tracking=True)
    usual_amount = fields.Char(string="Cantidad habitual de consumo", tracking=True)
    last_consumption = fields.Date(string="Fecha del último consumo", tracking=True)
    usual_treatment = fields.Text(string="Tratamiento habitual", tracking=True)

    _resident_unique = models.Constraint(
        "UNIQUE(resident_id)", "El residente ya tiene una entrevista de ingreso.",
    )
