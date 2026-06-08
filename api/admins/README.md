# VettamHR Admin Panel API

This module implements the admin panel API for VettamHR with three admin roles:
- **Super Admin**: Full system access
- **Admin**: Operational access (no staff management)  
- **Dispute Manager**: Dispute-focused access only

## Phase 1 - Foundation ✅

### Implemented Features

#### Models
- `AdminProfile`: Stores admin role and profile information
- `AdminInvitation`: Handles admin invitation workflow

#### Management Commands
- `create_superadmin`: Creates the first Super Admin user

#### Authentication & Permissions
- `IsAdminUser`: Base admin permission
- `IsSuperAdmin`: Super Admin only
- `IsAdminOrSuperAdmin`: Admin + Super Admin (excludes Dispute Manager)
- `CanInviteAdmins`: Controls who can invite which roles
- `CanViewAnalytics`: Analytics access control
- `CanEditStaff`: Staff editing permissions
- `CanManageDisputes`: Dispute management access (all roles)

#### API Endpoints
- `GET /api/admin/me/`: Returns admin profile with role and permissions

## Phase 2 - Admin Invitation System ✅

### Implemented Features

#### Invitation Management
- `POST /api/admin/invitations/`: Send admin invitation (role-based permissions)
- `GET /api/admin/invitations/`: List invitations with filters
- `DELETE /api/admin/invitations/<id>/`: Cancel invitation (Super Admin only)
- `POST /api/admin/invitations/<id>/resend/`: Resend invitation email
- `POST /api/admin/invitations/<token>/accept/`: Accept invitation (public endpoint)

#### Staff Management
- `GET /api/admin/staff/`: List all admin users
- `PATCH /api/admin/staff/<id>/deactivate/`: Deactivate admin (Super Admin only)
- `PATCH /api/admin/staff/<id>/reactivate/`: Reactivate admin (Super Admin only)

#### Email Service
- HTML email templates for invitations
- Automatic email sending on invitation creation
- Email resend functionality

## Setup Instructions

### 1. Run Migrations
```bash
python manage.py makemigrations admins
python manage.py migrate
```

### 2. Create Super Admin
```bash
python manage.py create_superadmin --email superadmin@vettamhr.com --password YourSecurePassword123! --first-name John --last-name Doe
```

### 3. Test Login Flow
1. Use existing admin login: `POST /api/auth/login/admin/` **(Email and password only)**
2. Get admin profile: `GET /api/admin/me/`

## Admin Role Permissions

### Super Admin
- Complete system access
- Can invite all admin types (Super Admin, Admin, Dispute Manager)
- Can view/edit all data including staff NIN numbers
- Access to all modules

### Admin  
- Operational access to most features
- Can invite Admin and Dispute Manager (not Super Admin)
- Cannot view staff NIN numbers completely
- No access to Activity Logs or Subscription Settings

### Dispute Manager
- Dispute-focused access only
- Cannot invite other admins
- Read-only access to company/staff data
- No access to Analytics, Invitations, Activity Logs, Subscriptions

## API Response Example

`GET /api/admin/me/`
```json
{
  "user_id": 1,
  "email": "superadmin@vettamhr.com",
  "username": "superadmin@vettamhr.com_admin", 
  "admin_role": "super_admin",
  "admin_role_display": "Super Admin",
  "first_name": "John",
  "last_name": "Doe",
  "full_name": "John Doe",
  "is_active": true,
  "permissions": [
    "dashboard.view",
    "dashboard.action",
    "analytics.view",
    "companies.view",
    "companies.edit",
    "staff.view",
    "staff.edit", 
    "staff.reveal_nin",
    "disputes.view",
    "disputes.edit",
    "disputes.resolve",
    "invitations.create_all",
    "invitations.manage",
    "activity_logs.view",
    "subscriptions.view",
    "subscriptions.manage",
    "chat.access"
  ],
  "created_by_name": "System Bootstrap",
  "created_by_email": null
}
```

## API Endpoints Summary

### Authentication
- `GET /api/admin/me/` - Get current admin profile

### Invitations
- `POST /api/admin/invitations/` - Send invitation
- `GET /api/admin/invitations/` - List invitations (with filters: status, admin_role)
- `DELETE /api/admin/invitations/<id>/` - Cancel invitation
- `POST /api/admin/invitations/<id>/resend/` - Resend invitation
- `POST /api/admin/invitations/<token>/accept/` - Accept invitation (public)

### Staff Management
- `GET /api/admin/staff/` - List admin staff (with filters: admin_role, is_active)
- `PATCH /api/admin/staff/<id>/deactivate/` - Deactivate admin
- `PATCH /api/admin/staff/<id>/reactivate/` - Reactivate admin

## Permission Matrix

### Invitation Permissions
| Action | Super Admin | Admin | Dispute Manager |
|--------|:-----------:|:-----:|:---------------:|
| Send Super Admin invitation | ✅ | ❌ | ❌ |
| Send Admin invitation | ✅ | ✅ | ❌ |
| Send Dispute Manager invitation | ✅ | ✅ | ❌ |
| View all invitations | ✅ | Own only | ❌ |
| Cancel any invitation | ✅ | ❌ | ❌ |
| Resend invitation | ✅ | Own only | ❌ |

### Staff Management Permissions
| Action | Super Admin | Admin | Dispute Manager |
|--------|:-----------:|:-----:|:---------------:|
| View staff list | ✅ | ✅ | ✅ |
| Deactivate/Reactivate admin | ✅ | ❌ | ❌ |

## Example API Calls

### Send Invitation
```json
POST /api/admin/invitations/
{
  "email": "newadmin@company.com",
  "admin_role": "admin", 
  "invited_admin_name": "John Doe"
}
```

### List Invitations with Filter
```
GET /api/admin/invitations/?status=pending&admin_role=dispute_manager
```

### Accept Invitation
```json
POST /api/admin/invitations/550e8400-e29b-41d4-a716-446655440000/accept/
{
  "password": "SecurePassword123!",
  "confirm_password": "SecurePassword123!"
}
```

## Phase 3 - Dashboard & Company Management ✅

### Implemented Features

#### Admin Dashboard
- `GET /api/admin/dashboard/` - Role-based dashboard with statistics
- **Statistics**: Total companies, employees, active/closed disputes
- **Recent Data**: Latest 5 companies, disputes, activities
- **Role-specific**: Different dashboard data per admin type

#### Company Management
- `GET /api/admin/companies/` - List companies with filters & pagination
- `GET /api/admin/companies/<id>/` - Detailed company view
- `PATCH /api/admin/companies/<id>/` - Update company (Super Admin + Admin)
- `DELETE /api/admin/companies/<id>/` - Delete company (Super Admin only)
- `GET /api/admin/companies/stats/` - Company statistics
- `PATCH /api/admin/companies/<id>/activate/` - Activate company
- `PATCH /api/admin/companies/<id>/deactivate/` - Deactivate company

#### Company Filters
- **Search**: company_name, email, registration_number
- **Status**: active/inactive companies
- **Industry**: filter by industry type
- **Location**: city, state, country filters

#### Model Updates
- Added `industry` field to Company model
- Enhanced company serializers with employee counts and statistics

## API Endpoints Summary

### Dashboard
- `GET /api/admin/dashboard/` - Role-based dashboard

### Company Management
- `GET /api/admin/companies/` - List companies (with filters)
- `GET /api/admin/companies/stats/` - Company statistics  
- `GET /api/admin/companies/<id>/` - Company details
- `PATCH /api/admin/companies/<id>/` - Update company
- `DELETE /api/admin/companies/<id>/` - Delete company
- `PATCH /api/admin/companies/<id>/activate/` - Activate
- `PATCH /api/admin/companies/<id>/deactivate/` - Deactivate

## Dashboard Response Example

`GET /api/admin/dashboard/`
```json
{
  "total_companies": 25,
  "total_employees": 150,
  "total_active_disputes": 3,
  "total_closed_disputes": 12,
  "admin_role": "super_admin",
  "available_actions": [
    "view_dashboard", "manage_companies", "manage_employees",
    "manage_disputes", "manage_admins", "view_analytics"
  ],
  "recent_companies": [
    {
      "id": 5,
      "company_name": "TechCorp Inc",
      "business_email": "contact@techcorp.com",
      "total_employees": 12,
      "status_display": "Active",
      "created_at": "2026-06-07T10:00:00Z"
    }
  ],
  "recent_disputes": [
    {
      "id": 3,
      "dispute_type": "review",
      "dispute_type_display": "Review",
      "title": "Performance Review Dispute",
      "employee_name": "John Doe",
      "company_name": "TechCorp Inc",
      "status": "open",
      "priority": "medium"
    }
  ]
}
```

## Company Management Examples

### List Companies with Filters
```
GET /api/admin/companies/?status=active&industry=technology&city=New%20York
```

### Company Statistics
```json
GET /api/admin/companies/stats/
{
  "total_companies": 25,
  "active_companies": 23,
  "inactive_companies": 2,
  "companies_this_month": 5,
  "total_staff_across_companies": 150
}
```

### Update Company
```json
PATCH /api/admin/companies/1/
{
  "company_name": "Updated Company Name",
  "business_email": "new@company.com",
  "industry": "Financial Services",
  "is_active": true
}
```

## Permission Matrix - Company Management

| Action | Super Admin | Admin | Dispute Manager |
|--------|:-----------:|:-----:|:---------------:|
| View companies list | ✅ | ✅ | ✅ (read-only) |
| View company details | ✅ | ✅ | ✅ (read-only) |
| Update company | ✅ | ✅ | ❌ |
| Delete company | ✅ | ❌ | ❌ |
| Activate/Deactivate | ✅ | ✅ | ❌ |
| View statistics | ✅ | ✅ | ✅ |

## Next Phase: Staff Network

The next phase will implement employee/staff management with role-based permissions and NIN security features.