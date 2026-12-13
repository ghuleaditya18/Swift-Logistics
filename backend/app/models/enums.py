from enum import Enum

class UserRole(str, Enum):
    ADMIN = "admin"
    DISPATCHER = "dispatcher"
    DRIVER = "driver"


class VehicleType(str, Enum):
    BICYCLE = 'bicycle'
    MOTORCYCLE = 'motorcycle'
    CAR = "car"
    VAN = "van"
    TRUCK = "truck"

class DriverStatus(str, Enum):
    AVAILABLE = "available"
    BUSY = "busy"
    OFFLINE = "offline"

class OrderCategory(str, Enum):
    Document = "document"
    PARCEL = "parcel"
    FRAGILE = "fragile"
    FOOD = "food"
    BULK = "bulk"

class OrderStatus(str, Enum):
    PENDING = 'pending'
    ASSIGNED = "assigned"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"

class ProofType(str, Enum):
    PHOTO = "photo"
    SIGNATURE = "signature"