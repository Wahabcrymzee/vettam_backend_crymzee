from django.contrib import admin

from api.companies.models import Company, CompanyBankDetail, CompanyMember

admin.site.register(Company)
admin.site.register(CompanyBankDetail)
admin.site.register(CompanyMember)
