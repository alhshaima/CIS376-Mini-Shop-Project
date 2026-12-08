"""Pydantic models keep form validation in Python."""

from decimal import Decimal

from pydantic import BaseModel, EmailStr, Field, field_validator


class CheckoutForm(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    address: str = Field(min_length=10, max_length=500)

    @field_validator("name", "email", "address", mode="before")
    @classmethod
    def clean_input(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def email_length(cls, value):
        if len(value) > 200:
            raise ValueError("Email must be at most 200 characters.")
        return value


class ProductForm(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    price: Decimal = Field(ge=0, decimal_places=2)
    stock_quantity: int = Field(ge=0, le=2147483647)
    image_url: str = Field(default="", max_length=500)
    category_id: int = Field(gt=0)
    is_active: bool = True



class RegistrationForm(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name", "email", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        if len(value) > 255:
            raise ValueError("Email address is too long.")
        return value.lower()


class CustomerLoginForm(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class CartQuantityForm(BaseModel):
    quantity: int = Field(gt=0, le=2147483647)

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_whole_number(cls, value):
        if type(value) is int:
            return value
        if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
            return int(value)
        raise ValueError("Quantity must be a positive whole number.")


class ProfileForm(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=255)

    @field_validator("full_name", "email", "phone", "address", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        if len(value) > 255:
            raise ValueError("Email address is too long.")
        return value.lower()

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        if value and (not any(c.isdigit() for c in value) or any(c not in "0123456789+()- ." for c in value)):
            raise ValueError("Enter a valid phone number.")
        return value


class AdminCustomerCreateForm(ProfileForm):
    password: str = Field(min_length=8, max_length=128)


class PasswordChangeForm(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)