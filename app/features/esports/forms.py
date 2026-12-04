from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField
from wtforms.validators import DataRequired


class CsvFileForm(FlaskForm):
    csv_filename = StringField("CSV Filename", validators=[DataRequired()])

    class Meta:
        csrf = False  # disable CSRF because is subform


class EsportsForm(FlaskForm):
    submit = SubmitField("Save esports")
