from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MedicalAdministrationSlot(models.Model):
    """Time-of-day slot of the administration sheet (breakfast, lunch...), editable by the client.

    A slot runs from its start hour until the start of the next one; the hours before the first
    start belong to the last slot of the day."""
    _name = 'cs.medical.administration.slot'
    _description = 'Franja de la hoja de administración'
    _order = 'hour_from, id'

    name = fields.Char(string='Franja', required=True, translate=True)
    hour_from = fields.Float(string='Desde las', required=True, help='Hora local de inicio, p. ej. 6:00.')

    _hour_from_unique = models.Constraint('unique(hour_from)', 'Ya hay una franja que empieza a esa hora.')

    @api.constrains('hour_from')
    def _check_hour_from(self):
        for slot in self:
            if not 0.0 <= slot.hour_from < 24.0:
                raise ValidationError(_('La hora de inicio debe estar entre 00:00 y 23:59.'))

    @api.model
    def _slot_for_hour(self, hour: float):
        slots = self.search([])
        if not slots:
            return self.browse()
        earlier = slots.filtered(lambda s: s.hour_from <= hour)
        return earlier[-1] if earlier else slots[-1]

    def _regroup_doses(self):
        """Re-assign the slot of today's and future doses after the slots changed."""
        today = fields.Date.context_today(self)
        self.env['cs.medical.administration'].sudo().search(
            [('scheduled_date', '>=', today)])._assign_slot()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._regroup_doses()
        return records

    def write(self, vals):
        result = super().write(vals)
        self._regroup_doses()
        return result

    def unlink(self):
        result = super().unlink()
        self.browse()._regroup_doses()
        return result
