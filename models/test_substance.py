from odoo import fields, models


class MedicalTestSubstance(models.Model):
    _name = "cs.medical.test.substance"
    _description = "Sustancia de un test de drogas"
    _order = "name"

    name = fields.Char(string="Sustancia", required=True, translate=True)

    _name_unique = models.Constraint("unique(name)", "Esa sustancia ya existe.")
