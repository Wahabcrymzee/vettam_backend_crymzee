"""
Paystack API integration service for VettamHR subscription payments.
Handles all Paystack REST API calls and webhook validation.
"""

import hashlib
import hmac
import json
import requests
import logging
from typing import Dict, Optional
from decimal import Decimal

from django.conf import settings

logger = logging.getLogger(__name__)

PAYSTACK_BASE_URL = "https://api.paystack.co"


class PaystackAPI:
    """
    Wrapper for Paystack REST API calls.
    Handles initialization, verification, and subscription management.
    """
    
    def __init__(self):
        self.secret_key = settings.PAYSTACK_SECRET_KEY
        self.public_key = settings.PAYSTACK_PUBLIC_KEY
        self.headers = {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _parse_json_safely(payload: Optional[str]):
        if not payload:
            return None
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _normalize_identifier(value: Optional[str]) -> str:
        """Trim whitespace and stray quotes from externally managed identifiers."""
        if not value:
            return ""
        return value.strip().strip('"').strip("'")

    @staticmethod
    def _is_channel_validation_error(response_text: str) -> bool:
        """Detect Paystack invalid_params channel validation errors."""
        if not response_text:
            return False
        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError:
            return False

        code = str(payload.get("code") or "").lower()
        message = str(payload.get("message") or "").lower()
        return code == "invalid_params" and "no active channel" in message
    
    def initialize_transaction(
        self, 
        email: str, 
        amount_naira: Decimal, 
        plan_code: str = None,
        reference: str = None, 
        callback_url: str = None,
        metadata: dict = None,
        channels: Optional[list[str]] = None,
    ) -> Dict:
        """
        Initialize a Paystack transaction for subscription or one-time payment.
        
        Args:
            email: Customer email address
            amount_naira: Amount in Naira (will be converted to kobo)
            plan_code: Paystack plan code for subscription payments
            reference: Unique transaction reference
            callback_url: URL to redirect after payment
            metadata: Additional metadata for the transaction
            
        Returns:
            Dict containing authorization_url and access_code
        """
        payload = {
            "email": email,
            "amount": int(amount_naira * 100),  # Convert to kobo
        }
        
        if plan_code:
            payload["plan"] = plan_code
        if reference:
            payload["reference"] = reference
        if callback_url:
            payload["callback_url"] = callback_url
        if metadata:
            payload["metadata"] = metadata
        if channels:
            payload["channels"] = channels
        
        try:
            # Validate that we have API keys configured
            if not self.secret_key or self.secret_key == "sk_test_your_secret_key_here":
                logger.error("Paystack secret key not configured properly")
                return {
                    "status": False, 
                    "message": "Paystack secret key not configured. Check your .env file.",
                    "error": "INVALID_CONFIG"
                }
            
            response = requests.post(
                f"{PAYSTACK_BASE_URL}/transaction/initialize",
                headers=self.headers,
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Paystack transaction initialized: {reference}")
            return result
            
        except requests.exceptions.HTTPError as e:
            response_text = e.response.text if e.response is not None else ""
            response_code = e.response.status_code if e.response is not None else "HTTP_ERROR"
            parsed_error_body = self._parse_json_safely(response_text)
            logger.error(
                "Paystack initialize failed status=%s reference=%s response=%s",
                response_code,
                reference,
                response_text,
            )

            # Some Paystack merchant setups reject explicit channel filters
            # despite dashboard channels being enabled. Retry once without channels.
            if channels and self._is_channel_validation_error(response_text):
                retry_payload = dict(payload)
                retry_payload.pop("channels", None)
                try:
                    retry_response = requests.post(
                        f"{PAYSTACK_BASE_URL}/transaction/initialize",
                        headers=self.headers,
                        json=retry_payload,
                        timeout=30,
                    )
                    retry_response.raise_for_status()
                    retry_result = retry_response.json()
                    logger.warning(
                        "Paystack initialize recovered by retrying without channels for reference=%s",
                        reference,
                    )
                    return retry_result
                except requests.exceptions.HTTPError as retry_http_error:
                    retry_response_text = (
                        retry_http_error.response.text if retry_http_error.response is not None else str(retry_http_error)
                    )
                    retry_status_code = (
                        retry_http_error.response.status_code if retry_http_error.response is not None else "HTTP_ERROR"
                    )
                    retry_parsed_error_body = self._parse_json_safely(retry_response_text)
                    logger.error(
                        "Paystack initialize fallback failed status=%s reference=%s response=%s",
                        retry_status_code,
                        reference,
                        retry_response_text,
                    )
                    return {
                        "status": False,
                        "message": f"Paystack API error: {retry_status_code}",
                        "error": "HTTP_ERROR",
                        "details": retry_parsed_error_body or retry_response_text,
                    }
                except requests.exceptions.RequestException as retry_exc:
                    logger.error("Paystack retry without channels failed reference=%s: %s", reference, retry_exc)

            return {
                "status": False, 
                "message": f"Paystack API error: {response_code}",
                "error": "HTTP_ERROR",
                "details": parsed_error_body or response_text,
            }
        except requests.exceptions.RequestException as e:
            logger.error(f"Paystack initialization failed: {e}")
            return {
                "status": False, 
                "message": str(e),
                "error": "REQUEST_ERROR"
            }
        except Exception as e:
            logger.error(f"Unexpected error during Paystack initialization: {e}")
            return {
                "status": False, 
                "message": "Initialization failed",
                "error": "UNKNOWN_ERROR"
            }
    
    def verify_transaction(self, reference: str) -> Dict:
        """
        Verify a transaction by its reference.
        
        Args:
            reference: Transaction reference to verify
            
        Returns:
            Dict containing transaction verification details
        """
        try:
            response = requests.get(
                f"{PAYSTACK_BASE_URL}/transaction/verify/{reference}",
                headers=self.headers,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Transaction verified: {reference} - Status: {result.get('data', {}).get('status')}")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Transaction verification failed: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error during transaction verification: {e}")
            return {"status": False, "message": "Verification failed"}
    
    def get_subscription(self, subscription_code: str) -> Dict:
        """
        Fetch subscription details by code.
        
        Args:
            subscription_code: Paystack subscription code
            
        Returns:
            Dict containing subscription details
        """
        subscription_code = self._normalize_identifier(subscription_code)

        try:
            response = requests.get(
                f"{PAYSTACK_BASE_URL}/subscription/{subscription_code}",
                headers=self.headers,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Subscription details fetched: {subscription_code}")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch subscription: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error fetching subscription: {e}")
            return {"status": False, "message": "Fetch failed"}
    
    def cancel_subscription(self, subscription_code: str, email_token: str) -> Dict:
        """
        Cancel a user's subscription.
        
        Args:
            subscription_code: Paystack subscription code
            email_token: Email token for verification
            
        Returns:
            Dict containing cancellation response
        """
        subscription_code = self._normalize_identifier(subscription_code)
        email_token = self._normalize_identifier(email_token)

        payload = {
            "code": subscription_code,
            "token": email_token,
        }
        
        try:
            response = requests.post(
                f"{PAYSTACK_BASE_URL}/subscription/disable",
                headers=self.headers,
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Subscription cancelled: {subscription_code}")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to cancel subscription: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error cancelling subscription: {e}")
            return {"status": False, "message": "Cancellation failed"}
    
    def list_plans(self) -> Dict:
        """
        List all subscription plans on Paystack account.
        
        Returns:
            Dict containing all available plans
        """
        try:
            response = requests.get(
                f"{PAYSTACK_BASE_URL}/plan",
                headers=self.headers,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info("Paystack plans fetched successfully")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch plans: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error fetching plans: {e}")
            return {"status": False, "message": "Fetch failed"}
    
    def create_plan(
        self,
        name: str,
        amount: Decimal,
        interval: str,
        description: str = ""
    ) -> Dict:
        """
        Create a new subscription plan on Paystack.
        
        Args:
            name: Plan name
            amount: Plan amount in Naira
            interval: Billing interval (monthly, annually, etc.)
            description: Plan description
            
        Returns:
            Dict containing created plan details
        """
        payload = {
            "name": name,
            "amount": int(amount * 100),  # Convert to kobo
            "interval": interval,
        }
        
        if description:
            payload["description"] = description
        
        try:
            response = requests.post(
                f"{PAYSTACK_BASE_URL}/plan",
                headers=self.headers,
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Paystack plan created: {name}")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to create plan: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error creating plan: {e}")
            return {"status": False, "message": "Plan creation failed"}

    def update_plan(
        self,
        plan_code: str,
        *,
        name: Optional[str] = None,
        amount: Optional[Decimal] = None,
        interval: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Dict:
        """
        Update an existing subscription plan on Paystack.

        Args:
            plan_code: Existing Paystack plan code (e.g. PLN_xxxxxxxxxxxx)
            name: Plan name
            amount: Plan amount in Naira
            interval: Paystack billing interval (monthly, biannually, annually)
            description: Plan description

        Returns:
            Dict containing updated plan details
        """
        plan_code = self._normalize_identifier(plan_code)

        payload = {}
        if name is not None:
            payload["name"] = name
        if amount is not None:
            payload["amount"] = int(amount * 100)  # Convert to kobo
        if interval is not None:
            payload["interval"] = interval
        if description is not None:
            payload["description"] = description or ""

        if not payload:
            return {"status": True, "message": "No Paystack fields changed"}

        existing_plan = self.get_plan(plan_code)
        if not existing_plan.get("status"):
            return {
                "status": False,
                "message": "Paystack plan code could not be found in the current Paystack integration.",
                "error": "INVALID_PLAN_CODE",
                "details": existing_plan.get("message") or existing_plan.get("details") or existing_plan,
            }

        try:
            response = requests.put(
                f"{PAYSTACK_BASE_URL}/plan/{plan_code}",
                headers=self.headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()

            logger.info(f"Paystack plan updated: {plan_code}")
            return result

        except requests.exceptions.HTTPError as e:
            response_text = e.response.text if e.response is not None else ""
            logger.error(
                "Failed to update plan %s: %s - %s",
                plan_code,
                e.response.status_code if e.response is not None else "HTTP_ERROR",
                response_text,
            )
            return {
                "status": False,
                "message": f"Paystack API error: {e.response.status_code}" if e.response is not None else str(e),
                "error": "HTTP_ERROR",
                "details": response_text,
            }
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to update plan {plan_code}: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error updating plan {plan_code}: {e}")
            return {"status": False, "message": "Plan update failed"}

    def get_plan(self, plan_code: str) -> Dict:
        """Fetch a Paystack plan by its code, used as a preflight check before update."""
        plan_code = self._normalize_identifier(plan_code)

        try:
            response = requests.get(
                f"{PAYSTACK_BASE_URL}/plan/{plan_code}",
                headers=self.headers,
                timeout=30,
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            response_text = getattr(getattr(e, "response", None), "text", "")
            logger.error(
                "Failed to fetch plan %s before update: %s - %s",
                plan_code,
                getattr(getattr(e, "response", None), "status_code", "HTTP_ERROR"),
                response_text,
            )
            return {
                "status": False,
                "message": f"Paystack API error: {getattr(getattr(e, 'response', None), 'status_code', '')}".strip(),
                "error": "HTTP_ERROR",
                "details": response_text,
            }
    
    def create_customer(self, email: str, first_name: str = "", last_name: str = "") -> Dict:
        """
        Create a customer on Paystack.
        
        Args:
            email: Customer email
            first_name: Customer first name
            last_name: Customer last name
            
        Returns:
            Dict containing customer creation response
        """
        payload = {"email": email}
        
        if first_name:
            payload["first_name"] = first_name
        if last_name:
            payload["last_name"] = last_name
        
        try:
            response = requests.post(
                f"{PAYSTACK_BASE_URL}/customer",
                headers=self.headers,
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Paystack customer created: {email}")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to create customer: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error creating customer: {e}")
            return {"status": False, "message": "Customer creation failed"}
    
    @staticmethod
    def verify_webhook_signature(payload_body: bytes, signature: str) -> bool:
        """
        Verify that a webhook request came from Paystack.
        Compare HMAC-SHA512 of the raw request body with the x-paystack-signature header.
        
        Args:
            payload_body: Raw request body as bytes
            signature: Signature from x-paystack-signature header
            
        Returns:
            True if signature is valid, False otherwise
        """
        try:
            secret = settings.PAYSTACK_SECRET_KEY.encode('utf-8')
            computed = hmac.new(
                secret, 
                msg=payload_body, 
                digestmod=hashlib.sha512
            ).hexdigest()
            
            return hmac.compare_digest(computed, signature)
            
        except Exception as e:
            logger.error(f"Webhook signature verification failed: {e}")
            return False
    
    def get_transaction(self, transaction_id: str) -> Dict:
        """
        Get transaction details by ID.
        
        Args:
            transaction_id: Paystack transaction ID
            
        Returns:
            Dict containing transaction details
        """
        try:
            response = requests.get(
                f"{PAYSTACK_BASE_URL}/transaction/{transaction_id}",
                headers=self.headers,
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            logger.info(f"Transaction details fetched: {transaction_id}")
            return result
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch transaction: {e}")
            return {"status": False, "message": str(e)}
        except Exception as e:
            logger.error(f"Unexpected error fetching transaction: {e}")
            return {"status": False, "message": "Fetch failed"}

    def charge_authorization(
        self,
        *,
        authorization_code: str,
        email: str,
        amount_naira: Decimal,
        reference: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> Dict:
        """Charge a previously saved reusable authorization code."""
        payload = {
            "authorization_code": self._normalize_identifier(authorization_code),
            "email": email,
            "amount": int(amount_naira * 100),
        }
        if reference:
            payload["reference"] = reference
        if metadata:
            payload["metadata"] = metadata

        try:
            response = requests.post(
                f"{PAYSTACK_BASE_URL}/transaction/charge_authorization",
                headers=self.headers,
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()
            logger.info("Charged reusable authorization for %s", email)
            return result
        except requests.exceptions.HTTPError as e:
            response_text = e.response.text if e.response is not None else ""
            return {
                "status": False,
                "message": f"Paystack API error: {e.response.status_code}" if e.response is not None else str(e),
                "error": "HTTP_ERROR",
                "details": response_text,
            }
        except requests.exceptions.RequestException as e:
            return {"status": False, "message": str(e), "error": "REQUEST_ERROR"}
        except Exception as e:
            return {"status": False, "message": "Authorization charge failed", "error": str(e)}


class PaystackService:
    """
    Higher-level service class that combines Paystack API calls with business logic.
    """
    
    def __init__(self):
        self.api = PaystackAPI()

    @staticmethod
    def get_trial_authorization_setup_amount() -> Decimal:
        """
        Return a safe trial setup amount in Naira for Paystack initialization.

        Paystack requires amount > 0, so we normalize bad/zero values to the
        configured minimum instead of letting requests fail with invalid_amount.
        """
        configured_amount = Decimal(str(getattr(settings, "TRIAL_AUTHORIZATION_SETUP_AMOUNT_NAIRA", "0")))
        minimum_amount = Decimal(str(getattr(settings, "PAYSTACK_MIN_TRANSACTION_AMOUNT_NAIRA", "1.00")))

        if configured_amount <= 0:
            logger.warning(
                "TRIAL_AUTHORIZATION_SETUP_AMOUNT_NAIRA=%s is invalid for Paystack; using minimum %s",
                configured_amount,
                minimum_amount,
            )
            return minimum_amount

        return configured_amount

    @staticmethod
    def get_allowed_channels() -> list[str]:
        """Get allowed Paystack channels from settings, defaulting to card only."""
        raw_channels = str(getattr(settings, "PAYSTACK_ALLOWED_CHANNELS", "card") or "")
        parsed_channels = [c.strip() for c in raw_channels.split(',') if c.strip()]
        return parsed_channels or ["card"]
    
    def initialize_subscription_payment(
        self,
        company,
        plan,
        user_email: str,
        reference: str,
        callback_url: str = None,
        use_plan: bool = False
    ) -> Dict:
        """
        Initialize payment for a subscription plan.
        
        Args:
            company: Company instance
            plan: SubscriptionPlan instance
            user_email: Email for payment
            reference: Transaction reference
            callback_url: Optional callback URL
            use_plan: If True, use Paystack plan code. If False, do one-time payment
            
        Returns:
            Dict containing payment initialization response
        """
        metadata = {
            "company_id": company.id,
            "company_name": company.company_name,
            "plan_id": plan.id,
            "plan_name": plan.name,
            "plan_type": plan.plan_type,
            "billing_interval": plan.billing_interval,
        }
        
        plan_code = plan.paystack_plan_code if use_plan else None
        
        return self.api.initialize_transaction(
            email=user_email,
            amount_naira=plan.price,
            plan_code=plan_code,
            reference=reference,
            callback_url=callback_url,
            metadata=metadata,
            channels=self.get_allowed_channels(),
        )

    def initialize_trial_authorization(
        self,
        *,
        company,
        plan,
        user_email: str,
        reference: str,
        callback_url: Optional[str] = None,
        amount_naira: Optional[Decimal] = None,
    ) -> Dict:
        """
        Initialize a lightweight checkout used only to collect a reusable authorization.
        """
        verification_amount = amount_naira
        if verification_amount is None:
            verification_amount = self.get_trial_authorization_setup_amount()
        elif verification_amount <= 0:
            verification_amount = self.get_trial_authorization_setup_amount()

        metadata = {
            "company_id": company.id,
            "company_name": company.company_name,
            "plan_id": plan.id,
            "plan_name": plan.name,
            "plan_type": plan.plan_type,
            "billing_interval": plan.billing_interval,
            "purpose": "trial_authorization_setup",
        }

        return self.api.initialize_transaction(
            email=user_email,
            amount_naira=verification_amount,
            reference=reference,
            callback_url=callback_url,
            metadata=metadata,
            channels=self.get_allowed_channels(),
        )

    def charge_saved_authorization(
        self,
        *,
        authorization_code: str,
        email: str,
        amount_naira: Decimal,
        reference: str,
        metadata: Optional[dict] = None,
    ) -> Dict:
        return self.api.charge_authorization(
            authorization_code=authorization_code,
            email=email,
            amount_naira=amount_naira,
            reference=reference,
            metadata=metadata,
        )
    
    def sync_plans_with_paystack(self):
        """
        Sync local subscription plans with Paystack plans.
        This can be used to verify or update plan codes.
        """
        from .models import SubscriptionPlan
        
        response = self.api.list_plans()
        if not response.get('status'):
            logger.error("Failed to fetch plans from Paystack")
            return False
        
        paystack_plans = response.get('data', [])
        local_plans = SubscriptionPlan.objects.all()
        
        for local_plan in local_plans:
            # Find matching Paystack plan
            matching_plan = next(
                (p for p in paystack_plans if p.get('plan_code') == local_plan.paystack_plan_code),
                None
            )
            
            if not matching_plan:
                logger.warning(f"Local plan {local_plan} not found in Paystack")
            else:
                logger.info(f"Plan {local_plan} synced with Paystack")
        
        return True

    @staticmethod
    def _map_billing_interval_to_paystack(interval: str) -> str:
        """Map local billing interval values to Paystack interval values."""
        mapping = {
            "monthly": "monthly",
            "semi_annual": "biannually",
            "annual": "annually",
        }
        return mapping.get(interval, "monthly")

    def update_plan_from_local(self, plan, changed_fields: Optional[dict] = None) -> Dict:
        """
        Push local `SubscriptionPlan` edits to the corresponding Paystack plan.

        Expects `plan.paystack_plan_code` to be present.
        """
        if not plan.paystack_plan_code:
            return {
                "status": False,
                "message": "Local plan has no paystack_plan_code configured",
            }

        changed_fields = changed_fields or {}
        payload = {}

        if 'name' in changed_fields:
            payload['name'] = plan.name
        if 'price' in changed_fields:
            payload['amount'] = plan.price
        if 'billing_interval' in changed_fields:
            payload['interval'] = self._map_billing_interval_to_paystack(plan.billing_interval)
        if 'description' in changed_fields:
            payload['description'] = plan.description or ""

        return self.api.update_plan(
            plan_code=plan.paystack_plan_code,
            **payload,
        )