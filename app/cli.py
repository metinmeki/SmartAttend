import click

from . import db


def register_cli(app):
    @app.cli.command("create-user")
    @click.argument("username")
    @click.argument("password")
    @click.option("--name", default=None, help="Full name")
    @click.option("--admin", is_flag=True, help="Create an admin instead of a teacher")
    def create_user(username, password, name, admin):
        """Create a user:  flask --app run create-user ali 1234 --name "Ali Ahmed" """
        from .models import User

        if User.query.filter_by(username=username).first():
            click.echo("Username already exists.")
            return
        u = User(username=username, full_name=name or username, role="admin" if admin else "teacher")
        u.set_password(password)
        db.session.add(u)
        db.session.commit()
        click.echo(f"Created {u.role} '{username}'.")

    @app.cli.command("reset-db")
    @click.confirmation_option(prompt="This deletes ALL data. Continue?")
    def reset_db():
        """Delete and recreate all tables."""
        db.drop_all()
        db.create_all()
        from . import _create_default_admin

        _create_default_admin(app)
        click.echo("Database reset. Default admin created.")
