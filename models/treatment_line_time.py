from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MedicalTreatmentLineTime(models.Model):
    _name = "cs.medical.treatment.line.time"
    _description = "Hora de toma de una línea de tratamiento"
    _order = "time"

    line_id = fields.Many2one(
        "cs.medical.treatment.line", string="Línea", required=True, ondelete="cascade", index=True)
    time = fields.Float(string="Hora", required=True, help="Hora local, p. ej. 8:30.")

    _line_time_unique = models.Constraint(
        "unique(line_id, time)", "Esa hora ya está en la línea.")

    @api.constrains("time")
    def _check_time(self):
        for record in self:
            if not 0.0 <= record.time < 24.0:
                raise ValidationError(_("La hora debe estar entre 00:00 y 23:59."))
