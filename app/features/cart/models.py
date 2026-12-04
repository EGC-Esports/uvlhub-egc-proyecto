from app import db


class CarroCompra(db.Model):
    __tablename__ = "shopping_cart"
    __table_args__ = (db.UniqueConstraint("user_id", "dataset_id", name="uq_shopping_cart_user_dataset"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    dataset_id = db.Column(db.Integer, db.ForeignKey("data_set.id", ondelete="CASCADE"), nullable=False)

    user = db.relationship("User", back_populates="shopping_cart_items")
    dataset = db.relationship("BaseDataset", back_populates="shopping_cart_items")
