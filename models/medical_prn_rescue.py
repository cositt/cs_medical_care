# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .administration import ALERT_GROUP_XMLID
from .administration_utils import DEFAULT_TZ, local_to_utc, utc_to_local


class MedicalPrnRescue(models.Model):
    _name = 'cs.medical.prn.rescue'
    _description = 'Rescate PRN farmacológico'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'rescue_datetime desc, id desc'

    name = fields.Char(string='Referencia', required=True, copy=False, default='/')
    resident_id = fields.Many2one(
        'cs.resident',
        string='Residente',
        required=True,
        index=True,
        tracking=True,
        ondelete='restrict',
    )
    rescue_datetime = fields.Datetime(
        string='Fecha y hora',
        required=True,
        default=fields.Datetime.now,
        tracking=True,
    )
    line_id = fields.Many2one(
        'cs.medical.treatment.line',
        string='Medicación pautada',
        domain="[('is_prn', '=', True), ('resident_id', '=', resident_id), ('treatment_state', '=', 'active')]",
        ondelete='restrict',
        tracking=True,
        help='Pauta «si precisa» del residente. Al elegirla se rellenan medicamento, dosis, vía y motivo.',
    )
    doses_in_day = fields.Integer(
        string='Toma del día nº', compute='_compute_doses_in_day',
        help='Cuántas veces se ha dado esta medicación ese día, contando esta.',
    )
    exceeds_max = fields.Boolean(string='Supera el máximo', compute='_compute_doses_in_day')
    medication_name = fields.Char(
        string='Medicamento',
        required=True,
        tracking=True,
        help='Nombre del medicamento. Si cs_cima está instalado, se puede vincular al catálogo.',
    )
    dose = fields.Char(string='Dosis', required=True, tracking=True)
    route = fields.Selection(
        [
            ('oral', 'Oral'),
            ('sublingual', 'Sublingual'),
            ('intramuscular', 'Intramuscular'),
            ('intravenosa', 'Intravenosa'),
            ('subcutanea', 'Subcutánea'),
            ('topica', 'Tópica'),
            ('inhalada', 'Inhalada'),
            ('otro', 'Otro'),
        ],
        string='Vía de administración',
        required=True,
        default='oral',
        tracking=True,
    )
    reason = fields.Text(string='Motivo PRN', required=True, tracking=True)
    professional_id = fields.Many2one(
        'cs.worker',
        string='Administrado por',
        tracking=True,
        ondelete='set null',
        help='Monitora o profesional que administró el medicamento.',
    )
    effect_observed = fields.Text(string='Efecto observado')
    state = fields.Selection(
        [('draft', 'Borrador'), ('done', 'Registrado')],
        string='Estado',
        default='draft',
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )

    # ── Prescribed line ───────────────────────────────────────────────────────
    def _line_values(self, line):
        route = line.route if line.route != 'otra' else 'otro'
        return {
            'medication_name': line.description, 'dose': line.dose or '-',
            'route': route or 'oral', 'reason': line.prn_indication or '-',
        }

    @api.onchange('line_id')
    def _onchange_line_id(self):
        for rec in self.filtered('line_id'):
            for field, value in rec._line_values(rec.line_id).items():
                rec[field] = value

    @api.constrains('line_id', 'resident_id')
    def _check_line(self):
        for rec in self.filtered('line_id'):
            line = rec.line_id.sudo()
            if not line.is_prn:
                raise ValidationError(_('«%s» no es una medicación «si precisa».', line.description))
            if line.resident_id != rec.resident_id:
                raise ValidationError(_('La medicación pautada no es de este residente.'))

    def _day_window(self):
        """Naive-UTC [start, end) of the Madrid day this rescue belongs to."""
        self.ensure_one()
        day = utc_to_local(self.rescue_datetime, DEFAULT_TZ).date()
        return local_to_utc(day, 0.0, DEFAULT_TZ), local_to_utc(day + timedelta(days=1), 0.0, DEFAULT_TZ)

    @api.depends('line_id', 'rescue_datetime')
    def _compute_doses_in_day(self):
        for rec in self:
            rec.doses_in_day = 0
            rec.exceeds_max = False
            if not (rec.line_id and rec.rescue_datetime and rec.id):
                continue
            start, end = rec._day_window()
            count = self.sudo().search_count([
                ('line_id', '=', rec.line_id.id), ('rescue_datetime', '>=', start),
                ('rescue_datetime', '<', end), ('id', '!=', rec.id),
                '|', ('rescue_datetime', '<', rec.rescue_datetime),
                '&', ('rescue_datetime', '=', rec.rescue_datetime), ('id', '<', rec.id),
            ]) + 1
            rec.doses_in_day = count
            maximum = rec.line_id.sudo().prn_max_doses
            rec.exceeds_max = bool(maximum) and count > maximum

    def _alert_recipients(self):
        users = self.env['res.users']
        group = self.env.ref(ALERT_GROUP_XMLID, raise_if_not_found=False)
        if group:
            users |= self.env['res.users'].sudo().search([('group_ids', 'in', group.id)])
        users |= self.line_id.sudo().treatment_id.responsible_id.user_id
        return users or self.env.user

    def _warn_if_over_max(self):
        for rec in self.filtered('exceeds_max'):
            maximum = rec.line_id.sudo().prn_max_doses
            text = _('Se supera el máximo diario de %(max)s tomas de «%(med)s» (toma nº %(n)s del día).',
                     max=maximum, med=rec.medication_name, n=rec.doses_in_day)
            rec.sudo().message_post(body=text)
            for user in rec._alert_recipients():
                rec.sudo().activity_schedule(
                    'mail.mail_activity_data_todo', user_id=user.id,
                    summary=_('PRN por encima del máximo: %s', rec.resident_id.name),
                )

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        Line = self.env['cs.medical.treatment.line'].sudo()
        for vals in vals_list:
            if vals.get('name', '/') in ('/', False, None):
                vals['name'] = seq.next_by_code('cs.medical.prn.rescue') or '/'
            if vals.get('line_id'):
                for field, value in self._line_values(Line.browse(vals['line_id'])).items():
                    if not vals.get(field):
                        vals[field] = value
        records = super().create(vals_list)
        records._warn_if_over_max()
        return records

    def action_confirm(self):
        for rec in self:
            rec.state = 'done'
