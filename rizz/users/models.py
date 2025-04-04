
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from rizz.users.managers import UserManager

class User(AbstractUser):
    username = models.CharField(max_length=150, unique=True, default='temp_user')
    name = models.CharField(_("Name of User"), blank=True, max_length=255)
    email = models.EmailField(_("email address"), unique=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def get_absolute_url(self):
        return reverse("users:detail", kwargs={"pk": self.pk})

    class Meta:
        app_label = 'users'
class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    address = models.CharField(max_length=255, blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    profile_picture = models.ImageField(upload_to='profile_pics/', blank=True, null=True)
    bio = models.TextField(blank=True, null=True)
    professional_title = models.CharField(max_length=255, blank=True, null=True, verbose_name="Professional Title")

    def __str__(self):
        return f"{self.user.name}'s Profile"

    class Meta:
        app_label = 'users'


class FreeTrialUser(models.Model):
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email
    
    class Meta:
        app_label = 'users'


#Admin picture
class AdminProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    profile_picture = models.ImageField(
        upload_to="admin_pictures/",
        blank=True, 
        null=True
    )
    bio = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.user.username}'s Profile"

    def save(self, *args, **kwargs):
        # Delete old picture when updating
        if self.pk:
            try:
                old_profile = AdminProfile.objects.get(pk=self.pk)
                if old_profile.profile_picture and self.profile_picture != old_profile.profile_picture:
                    old_profile.profile_picture.delete(save=False)
            except AdminProfile.DoesNotExist:
                pass
        super().save(*args, **kwargs)

    class Meta:
        app_label = 'users'

    
  #Contact us section  
class ContactRequest(models.Model):
    full_name = models.CharField(max_length=255)
    email = models.EmailField()
    subject = models.CharField(max_length=255)
    message = models.TextField()
    submitted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.full_name} - {self.subject}"
    
    class Meta:
        app_label = 'users'
    

# Simple rating feedback
class ContractRating(models.Model):
    rating = models.IntegerField()
    feedback = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        app_label = 'users'
        ordering = ['-created_at']   


# Suscription 
class Subscription(models.Model):
    email = models.EmailField(unique=True)
    subscribed_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    
    def __str__(self):
        return self.email
    
    class Meta:
        app_label = 'users'
        ordering = ['-subscribed_at']

