from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MedicalConsultationVitals(models.Model):
    """Vital signs and glycaemia taken during the consultation."""

    _inherit = 'cs.medical.consultation'

    blood_pressure_systolic = fields.Integer(string='Tensión sistólica (mmHg)')
    blood_pressure_diastolic = fields.Integer(string='Tensión diastólica (mmHg)')
    blood_pressure_text = fields.Char(string='Tensión arterial', compute='_compute_blood_pressure_text')
    heart_rate = fields.Integer(string='Pulso (lpm)')
    temperature = fields.Float(string='Temperatura (°C)', digits=(4, 1))
    oxygen_saturation = fields.Float(string='Saturación O2 (%)', digits=(4, 1))
    weight = fields.Float(string='Peso (kg)', digits=(5, 1))
    glycemia = fields.Float(string='Glucemia (mg/dL)', digits=(5, 1))
    glycemia_moment = fields.Selection(
        [('fasting', 'En ayunas'), ('postprandial', 'Tras comer'), ('random', 'Al azar')],
        string='Momento de la glucemia',
    )

    @api.depends('blood_pressure_systolic', 'blood_pressure_diastolic')
    def _compute_blood_pressure_text(self):
        for rec in self:
            has_both = rec.blood_pressure_systolic and rec.blood_pressure_diastolic
            rec.blood_pressure_text = (
                '%s/%s' % (rec.blood_pressure_systolic, rec.blood_pressure_diastolic) if has_both else False
            )

    @api.constrains(
        'blood_pressure_systolic', 'blood_pressure_diastolic', 'heart_rate', 'temperature',
        'oxygen_saturation', 'weight', 'glycemia',
    )
    def _check_vitals(self):
        numbers = ('blood_pressure_systolic', 'blood_pressure_diastolic', 'heart_rate', 'temperature',
                   'oxygen_saturation', 'weight', 'glycemia')
        for rec in self:
            if any(rec[name] < 0 for name in numbers):
                raise ValidationError(_('Las constantes no pueden ser negativas.'))
            if not 0 <= rec.oxygen_saturation <= 100:
                raise ValidationError(_('La saturación de oxígeno es un porcentaje entre 0 y 100.'))
            if (rec.blood_pressure_systolic and rec.blood_pressure_diastolic
                    and rec.blood_pressure_diastolic > rec.blood_pressure_systolic):
                raise ValidationError(_('La tensión diastólica no puede superar a la sistólica.'))
