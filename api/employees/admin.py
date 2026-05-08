from django.contrib import admin

from api.employees.models import EmployeeBankDetail, EmployeeProfile

admin.site.register(EmployeeProfile)
admin.site.register(EmployeeBankDetail)
