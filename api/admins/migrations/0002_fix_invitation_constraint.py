from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('admins', '0001_initial'),
    ]

    operations = [
        # Remove the old constraint
        migrations.RemoveConstraint(
            model_name='admininvitation',
            name='unique_pending_invitation_per_email',
        ),
        # Add the correct constraint
        migrations.AddConstraint(
            model_name='admininvitation',
            constraint=models.UniqueConstraint(
                fields=('email', 'status'),
                condition=models.Q(status='pending'),
                name='unique_pending_invitation_per_email'
            ),
        ),
    ]