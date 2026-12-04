from flask_wtf import FlaskForm
from wtforms import FieldList, FormField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import URL, DataRequired, Optional

from app.features.dataset.models import PublicationType
from app.features.esports.forms import CsvFileForm
from app.features.esports.validators import validate_csv_filename

DATASET_TYPE_UVL = "uvl"
DATASET_TYPE_ESPORTS = "esports"
DATASET_TYPE_CHOICES = [
    (DATASET_TYPE_UVL, "UVL Feature Models (.uvl)"),
    (DATASET_TYPE_ESPORTS, "Esports Valorant Matches (.csv)"),
]


class AuthorForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    affiliation = StringField("Affiliation")
    orcid = StringField("ORCID")
    gnd = StringField("GND")

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_author(self):
        return {
            "name": self.name.data,
            "affiliation": self.affiliation.data,
            "orcid": self.orcid.data,
        }


class FeatureModelForm(FlaskForm):
    uvl_filename = StringField("UVL Filename", validators=[DataRequired()])
    title = StringField("Title", validators=[Optional()])
    desc = TextAreaField("Description", validators=[Optional()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[Optional()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    version = StringField("UVL Version")
    authors = FieldList(FormField(AuthorForm))

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_fmmetadata(self):
        return {
            "uvl_filename": self.uvl_filename.data,
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": self.publication_type.data,
            "publication_doi": self.publication_doi.data,
            "tags": self.tags.data,
            "uvl_version": self.version.data,
        }


class DataSetForm(FlaskForm):
    dataset_type = SelectField(
        "Dataset type",
        choices=DATASET_TYPE_CHOICES,
        default=DATASET_TYPE_UVL,
        validators=[Optional()],
    )
    title = StringField("Title", validators=[DataRequired()])
    desc = TextAreaField("Description", validators=[DataRequired()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[DataRequired()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    dataset_doi = StringField("Dataset DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    authors = FieldList(FormField(AuthorForm))
    feature_models = FieldList(FormField(FeatureModelForm), min_entries=0)
    csv_files = FieldList(FormField(CsvFileForm), min_entries=0)

    submit = SubmitField("Submit")

    def get_dataset_type(self) -> str:
        return (self.dataset_type.data or DATASET_TYPE_UVL).strip().lower()

    def get_csv_filenames(self) -> list[str]:
        return [entry.csv_filename.data.strip() for entry in self.csv_files if entry.csv_filename.data]

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        dataset_type = self.get_dataset_type()

        if dataset_type == DATASET_TYPE_ESPORTS:
            csv_names = self.get_csv_filenames()
            if not csv_names:
                self.csv_files.errors.append("Debes subir al menos un archivo CSV válido.")
                valid = False
            for csv_name in csv_names:
                try:
                    validate_csv_filename(csv_name)
                except ValueError as exc:
                    self.csv_files.errors.append(str(exc))
                    valid = False
        elif dataset_type == DATASET_TYPE_UVL:
            if len(self.feature_models) == 0:
                self.feature_models.errors.append("At least one UVL model is required.")
                valid = False

        return valid

    def get_dsmetadata(self):

        publication_type_converted = self.convert_publication_type(self.publication_type.data)

        return {
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": publication_type_converted,
            "publication_doi": self.publication_doi.data,
            "dataset_doi": self.dataset_doi.data,
            "tags": self.tags.data,
        }

    def convert_publication_type(self, value):
        for pt in PublicationType:
            if pt.value == value:
                return pt.name
        return "NONE"

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_feature_models(self):
        return [fm.get_feature_model() for fm in self.feature_models]
