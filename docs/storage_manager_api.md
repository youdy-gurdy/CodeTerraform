# Storage Manager API Specification

## 1. Overview

Storage Manager provides a unified interface for inventory queries, destination allocation, item transfers, and Pioneer cargo delivery.

The system is organized into three functional areas:

| Area | Module | Responsibility |
|---|---|---|
| Core | `storage.core` | Equipment discovery, inventory scanning, inventory queries, and destination allocation |
| Logistics | `storage.logistics` | Transfer validation, equipment adapters, and transfer execution |
| Integration | `storage.integrations` | Integration with Pioneer vehicles |

### 1.1 Architecture

```text
storage/
├── core/
│   ├── registry.py
│   ├── equipment.py
│   ├── scanners.py
│   ├── inventory.py
│   ├── query.py
│   └── destinations.py
│
├── logistics/
│   ├── adapters.py
│   └── transfer.py
│
└── integrations/
    └── pioneer.py
```

### 1.2 Design Principles

- Inventory queries are read-only.
- Item properties are preserved during inventory aggregation and transfers.
- Destination allocation does not reserve storage capacity.
- Transfers are validated before execution.
- Transfer completion is verified using the transfer API result.
- Equipment-specific behavior is handled through adapters.
- Pioneer cargo delivery uses destination allocation and the Transfer Executor.

### 1.3 Current Module Versions

| Module | Version |
|---|---:|
| Equipment Registry | v1.0 |
| Equipment Master | v1.0 |
| Equipment Scanners | v1.1 |
| Inventory Scanner | v1.1 |
| Inventory Query API | v1.0 |
| Destination Manager | v1.2 |
| Transfer Adapters | v1.3 |
| Transfer Executor | v1.2 |
| Pioneer Integration | v1.1 |

---

# 2. Inventory Query API

**Module:** `storage.core.query`  
**File:** `storage/core/query.py`  
**Version:** v1.0

The Inventory Query API provides read-only access to inventory data managed by Storage Manager.

It supports:

- Global Inventory
- Outpost Inventory
- Physical Equipment Inventory
- Nocturna Inventory
- Outpost material requirement checks

The API does not modify inventory, transfer items, or reserve storage capacity.

## 2.1 API Reference

| Function | Description | Return |
|---|---|---|
| `get_inventory_snapshot()` | Scan and return an inventory snapshot | `dict` |
| `get_global_inventory()` | Get Global Inventory totals | `dict` |
| `get_global_count(item_id, snapshot=None)` | Get a global item count | `int` |
| `get_outpost_inventory(outpost_id, snapshot=None)` | Get all item totals at an outpost | `dict` |
| `get_outpost_counts(outpost_id, item_ids, snapshot=None)` | Get one or multiple item counts at an outpost | `int` / `dict` |
| `get_equipment_inventory(equipment_id, snapshot=None)` | Get a physical equipment record | `dict` / `None` |
| `get_equipment_count(equipment_id, item_id, snapshot=None)` | Get an item count in physical equipment | `int` |
| `get_nocturna_inventory(snapshot=None)` | Get Nocturna Inventory totals | `dict` |
| `get_nocturna_count(item_id, snapshot=None)` | Get a Nocturna item count | `int` |
| `check_requirements(outpost_id, requirements, snapshot=None)` | Check material requirements at one outpost | `dict` |
| `has_item(item_id, required_count=1, snapshot=None)` | Check global item availability | `bool` |
| `get_missing_count(item_id, required_count, snapshot=None)` | Calculate the global item shortage | `int` / `float` |
| `get_inventory_report()` | Get a complete inventory snapshot | `dict` |

## 2.2 Inventory Snapshot

### `get_inventory_snapshot()`

```python
get_inventory_snapshot()
```

Scans inventory data and returns a snapshot that can be reused by other query functions.

**Arguments:** None.

**Return:** `dict`

| Key | Description |
|---|---|
| `success` | Whether the complete scan succeeded |
| `global` | Global item totals |
| `outposts` | Inventory data grouped by outpost |
| `equipment` | List of scanned physical storage equipment |
| `nocturna` | Nocturna Inventory item totals |
| `nocturna_count` | Total number of items in Nocturna Inventory |
| `nocturna_capacity` | Nocturna Inventory slot capacity |
| `nocturna_space` | Available Nocturna Inventory slots |
| `physical_totals` | Aggregated physical storage totals |
| `home_outpost_id` | Home outpost ID |
| `discovered_outposts` | List of discovered outpost IDs |
| `errors` | Inventory scan errors |

Example:

```python
snapshot = get_inventory_snapshot()

if snapshot["success"]:
    print(snapshot["global"])
    print(snapshot["outposts"])
```

### Snapshot Reuse

Query functions accept an optional `snapshot` argument.

Passing an existing snapshot allows multiple queries to use the same inventory scan.

```python
snapshot = get_inventory_snapshot()

iron = get_outpost_counts(
    "outpost_1",
    "iron_ingot",
    snapshot
)

glass = get_outpost_counts(
    "outpost_1",
    "glass",
    snapshot
)
```

**Important:**

- A snapshot represents inventory state at the time of scanning.
- Snapshots are not automatically refreshed.
- Obtain a new snapshot after inventory changes when current data is required.
- If `snapshot` is omitted, the function obtains a new snapshot as needed.
- `get_global_inventory()` and `get_inventory_report()` do not accept a snapshot argument.

## 2.3 Global Inventory

### `get_global_inventory()`

```python
get_global_inventory()
```

Returns item totals across all physical outposts and Nocturna Inventory.

**Return:** `dict`

```python
{
    "iron_ingot": 100,
    "glass": 200,
    "silicon": 50
}
```

The keys are item IDs and the values are total quantities.

### `get_global_count(item_id, snapshot=None)`

```python
get_global_count(item_id, snapshot=None)
```

Returns the quantity of an item in Global Inventory.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `item_id` | `str` | Yes | Item ID |
| `snapshot` | `dict` / `None` | No | Reusable inventory snapshot |

**Return:** `int`

Returns `0` if the item is not present.

## 2.4 Outpost Inventory

### `get_outpost_inventory(outpost_id, snapshot=None)`

```python
get_outpost_inventory(outpost_id, snapshot=None)
```

Returns item totals for one specified outpost.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `outpost_id` | `str` | Yes | Target outpost ID |
| `snapshot` | `dict` / `None` | No | Reusable inventory snapshot |

**Return:** `dict`

Example:

```python
{
    "iron_ingot": 100,
    "glass": 200
}
```

Returns an empty dictionary if the outpost is not found.

The home outpost includes Nocturna Inventory in its aggregated item totals. Other outposts contain their own physical storage totals.

### `get_outpost_counts(outpost_id, item_ids, snapshot=None)`

```python
get_outpost_counts(
    outpost_id,
    item_ids,
    snapshot=None
)
```

Returns one or multiple item quantities from a specified outpost.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `outpost_id` | `str` | Yes | Target outpost ID |
| `item_ids` | `str` / iterable | Yes | One item ID or a collection of item IDs |
| `snapshot` | `dict` / `None` | No | Reusable inventory snapshot |

Single-item query:

```python
count = get_outpost_counts(
    "outpost_1",
    "iron_ingot"
)
```

Return: `int`

Multiple-item query:

```python
counts = get_outpost_counts(
    "outpost_1",
    [
        "iron_ingot",
        "glass",
        "silicon"
    ]
)
```

Return: `dict`

**Return behavior:**

| `item_ids` | Return |
|---|---|
| `str` | Item quantity as `int` |
| Iterable | Dictionary of item IDs and quantities |

Items not present return `0`.

If the outpost does not exist, a single-item query returns `0`, while a multiple-item query returns a dictionary containing `0` for every requested item.

**Important:**

- Queries are restricted to the specified outpost.
- Inventory from other outposts is not included.
- Use Global Inventory functions for global totals.

## 2.5 Physical Equipment Inventory

### `get_equipment_inventory(equipment_id, snapshot=None)`

```python
get_equipment_inventory(
    equipment_id,
    snapshot=None
)
```

Returns the inventory record of a specific scanned storage equipment.

**Return:** `dict` or `None`

The equipment record includes:

- Equipment ID and name
- Equipment type
- Outpost ID and name
- Item count
- Capacity and available space
- Fill percentage
- Slot information
- Item stacks and their properties

Returns `None` if the equipment is not found.

### `get_equipment_count(equipment_id, item_id, snapshot=None)`

```python
get_equipment_count(
    equipment_id,
    item_id,
    snapshot=None
)
```

Returns the total quantity of an item in a specific equipment.

**Return:** `int`

Multiple matching stacks are aggregated.

Returns `0` if the equipment or item is not found.

**Scope limitation:** This API queries equipment included in the inventory scanner's registered storage equipment list. It does not automatically include every equipment type in the game. For example, Battery Chargers and Water Pumps are not part of the current inventory snapshot equipment list.

## 2.6 Nocturna Inventory

### `get_nocturna_inventory(snapshot=None)`

```python
get_nocturna_inventory(snapshot=None)
```

Returns all item totals in Nocturna Inventory.

**Return:** `dict`

### `get_nocturna_count(item_id, snapshot=None)`

```python
get_nocturna_count(item_id, snapshot=None)
```

Returns the quantity of a specified item in Nocturna Inventory.

**Return:** `int`

Returns `0` if the item is not present.

## 2.7 Outpost Requirement Check

### `check_requirements(outpost_id, requirements, snapshot=None)`

```python
check_requirements(
    outpost_id,
    requirements,
    snapshot=None
)
```

Checks whether one outpost has sufficient quantities of all required materials.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `outpost_id` | `str` | Yes | Target outpost ID |
| `requirements` | `dict` | Yes | Item IDs and required quantities |
| `snapshot` | `dict` / `None` | No | Reusable inventory snapshot |

Example:

```python
requirements = {
    "iron_ingot": 100,
    "glass": 200,
    "silicon": 50
}

result = check_requirements(
    "outpost_1",
    requirements
)
```

**Return:** `dict`

| Key | Description |
|---|---|
| `success` | Whether the check completed successfully |
| `outpost_id` | Target outpost ID |
| `all_satisfied` | Whether all requirements are satisfied |
| `available` | Available quantities |
| `required` | Required quantities |
| `missing` | Missing quantities |
| `error` | Error code or `None` |

Shortage calculation:

```python
missing = max(0, required - available)
```

Example:

```python
{
    "success": True,
    "outpost_id": "outpost_1",
    "all_satisfied": False,
    "available": {
        "iron_ingot": 80
    },
    "required": {
        "iron_ingot": 100
    },
    "missing": {
        "iron_ingot": 20
    },
    "error": None
}
```

If the outpost is not found:

- `success` is `False`.
- `all_satisfied` is `False`.
- `error` is `"OUTPOST_NOT_FOUND"`.

The check uses only the specified outpost's inventory. It does not aggregate other outposts or reserve materials.

## 2.8 Global Item Availability

### `has_item(item_id, required_count=1, snapshot=None)`

```python
has_item(
    item_id,
    required_count=1,
    snapshot=None
)
```

Checks whether Global Inventory contains at least the requested quantity.

**Return:** `bool`

```python
if has_item("iron_ingot", 100):
    print("ENOUGH")
```

### `get_missing_count(item_id, required_count, snapshot=None)`

```python
get_missing_count(
    item_id,
    required_count,
    snapshot=None
)
```

Calculates the shortage against Global Inventory.

**Return:** `int` or numeric value.

```python
missing = get_missing_count(
    "iron_ingot",
    150
)
```

Calculation:

```python
missing = max(0, required_count - available_count)
```

## 2.9 Inventory Report

### `get_inventory_report()`

```python
get_inventory_report()
```

Returns the same data structure as `get_inventory_snapshot()`.

**Return:** `dict`

---

# 3. Destination Manager

**Module:** `storage.core.destinations`  
**File:** `storage/core/destinations.py`  
**Version:** v1.2

The Destination Manager identifies suitable storage equipment for incoming items.

It allocates destination capacity based on:

- Item ID
- Exact item properties
- Existing item locations
- Available warehouse slots
- Storage Bin capacity

The manager does not transfer items or reserve storage capacity.

## 3.1 API Reference

| Function | Description | Return |
|---|---|---|
| `get_destinations(outpost_id, items)` | Allocate destinations for multiple item requests | `dict` |
| `get_destination(outpost_id, item_id, quantity, properties=None)` | Allocate a destination for one item request | `dict` |

## 3.2 Item Request Format

Each request must contain:

| Field | Type | Description |
|---|---|---|
| `item_id` | `str` | Item ID |
| `quantity` | `int` | Requested quantity |
| `properties` | `dict` / `None` | Exact item properties |

Example:

```python
items = [
    {
        "item_id": "iron_ingot",
        "quantity": 100,
        "properties": None
    },
    {
        "item_id": "portable_battery",
        "quantity": 4,
        "properties": {
            "batteryChargeWh": 50
        }
    }
]
```

Requests with the same item ID and identical properties are combined during normalization.

## 3.3 `get_destinations(outpost_id, items)`

```python
get_destinations(outpost_id, items)
```

Scans the inventory and allocates suitable destination equipment for each request.

**Return:** `dict`

| Key | Description |
|---|---|
| `success` | Whether all requested quantities were allocated |
| `reason` | Overall result description |
| `outpost_id` | Target outpost ID |
| `items` | Allocation results for each normalized request |
| `scan_errors` | Present when the inventory scan fails or the outpost is not found |

Each item allocation contains:

| Field | Description |
|---|---|
| `item_id` | Item ID |
| `properties` | Exact item properties |
| `requested` | Requested quantity |
| `allocated` | Allocated quantity |
| `unallocated` | Quantity that could not be allocated |
| `success` | Whether any quantity was allocated |
| `reason` | Allocation result description |
| `destinations` | Allocated destination records |

Each destination record contains:

| Field | Description |
|---|---|
| `equipment_id` | Destination equipment ID |
| `equipment_name` | Destination equipment name |
| `equipment_type` | Destination equipment type |
| `quantity` | Quantity assigned to this destination |
| `slot_count` | Number of slots allocated |
| `slot_index` | Existing or selected warehouse slot index, when applicable |

Example:

```python
result = get_destinations(
    "outpost_1",
    [
        {
            "item_id": "iron_ingot",
            "quantity": 100,
            "properties": None
        }
    ]
)

if result["success"]:
    destination = result["items"][0]["destinations"][0]
    print(destination["equipment_id"])
```

### Allocation Rules

The current implementation follows these rules:

1. Match existing item variants using exact properties.
2. Prefer an existing matching Warehouse slot when its capacity is sufficient.
3. Use an existing Storage Bin when it contains the matching item variant.
4. Otherwise, allocate an available empty Warehouse slot.
5. If no Warehouse slot is available, consider an empty Storage Bin.
6. Return unallocated quantities when sufficient capacity cannot be found.

The allocator avoids ambiguous storage layouts, including duplicate matching variants in multiple Warehouse slots or multiple storage locations.

A request may be partially allocated. In that case, `success` is `False` if any quantity remains unallocated.

**Important:**

- Allocation is based on a snapshot and is not a reservation.
- Repeated calls can return the same destination.
- Concurrent operations may invalidate a previous allocation.
- Re-scan and revalidate destinations before executing a transfer.

## 3.4 `get_destination(outpost_id, item_id, quantity, properties=None)`

```python
get_destination(
    outpost_id,
    item_id,
    quantity,
    properties=None
)
```

Convenience function for a single item request.

**Return:** `dict`

| Field | Description |
|---|---|
| `success` | Whether the complete quantity was allocated |
| `outpost_id` | Target outpost ID |
| `item_id` | Item ID |
| `properties` | Item properties |
| `requested` | Requested quantity |
| `allocated` | Allocated quantity |
| `unallocated` | Remaining quantity |
| `reason` | Allocation result |
| `destinations` | Destination records |

---

# 4. Transfer Adapters

**Module:** `storage.logistics.adapters`  
**File:** `storage/logistics/adapters.py`  
**Version:** v1.3

Transfer Adapters provide equipment-specific validation and transfer operations.

The Transfer Executor selects adapters based on the capabilities of the equipment components.

## 4.1 Supported Source Equipment

| Adapter | Equipment | Description |
|---|---|---|
| `PioneerSourceAdapter` | Pioneer | Reads cargo and transfers through Pioneer Output |
| `BatteryChargerSourceAdapter` | Battery Charger | Reads battery output |
| `SmelterSourceAdapter` | Smelter | Reads smelter output |
| `FabricatorSourceAdapter` | Fabricator | Reads fabricator output |
| `InventorySourceAdapter` | Nocturna Inventory | Reads inventory stacks |
| `WarehouseSourceAdapter` | Warehouse | Reads Warehouse slots |

## 4.2 Supported Destination Equipment

| Adapter | Equipment | Description |
|---|---|---|
| `SupplyDockDestinationAdapter` | Supply Dock | Validates active order requirements |
| `PioneerDestinationAdapter` | Pioneer | Validates cargo capacity |
| `BatteryChargerDestinationAdapter` | Battery Charger | Validates battery slots |
| `SmelterDestinationAdapter` | Smelter | Validates input capacity and material compatibility |
| `FabricatorDestinationAdapter` | Fabricator | Validates stockpile capacity |
| `InventoryDestinationAdapter` | Nocturna Inventory | Validates inventory capacity |
| `WarehouseDestinationAdapter` | Warehouse | Validates item-specific storage capacity |

Adapter selection is automatic. Applications should normally use the Transfer Executor rather than calling adapter classes directly.

## 4.3 Exact Item Variant Matching

Adapters use both item ID and item properties when reading item stacks.

A variant is identified by:

```python
{
    "item_id": "portable_battery",
    "properties": {
        "batteryChargeWh": 50
    }
}
```

Different property values are treated as different item variants.

Transfers use exact property matching to preserve item variants.

## 4.4 Warehouse and InputSlot Transfers

Warehouse transfers use the appropriate equipment transfer API or InputSlot connection.

InputSlot-based transfers:

- Connect to the source equipment.
- Verify the connected equipment ID.
- Transfer the requested item variant.
- Retry `busy` responses for up to 60 seconds, using 2-second retry intervals.

## 4.5 Battery Charger Restrictions

Battery Charger transfers are restricted to Warehouse connections.

Supported routes:

| Source | Destination | Support |
|---|---|---|
| Warehouse | Battery Charger | Yes |
| Battery Charger | Warehouse | Yes |
| Battery Charger | Battery Charger | No |
| Pioneer | Battery Charger | No |
| Other equipment | Battery Charger | No |
| Battery Charger | Other equipment | No |

Battery Charger operations require a local slot supplied by the script running on the Charger.

For Warehouse-to-Charger transfers, provide `local_input_slot`.

For Charger-to-Warehouse transfers, provide `local_output_slot`.

Remote access to the Charger slot is not supported by this integration.

---

# 5. Transfer Executor

**Module:** `storage.logistics.transfer`  
**File:** `storage/logistics/transfer.py`  
**Version:** v1.2

The Transfer Executor validates and executes item transfers between supported equipment.

It provides:

- Request validation
- Equipment and adapter resolution
- Source inventory validation
- Destination capacity validation
- Equipment-specific transfer execution
- Transfer result verification

## 5.1 API Reference

| Function | Description | Return |
|---|---|---|
| `preflight_transfer(...)` | Validate a transfer without moving items | `dict` |
| `execute_transfer(...)` | Validate and execute a transfer | `dict` |
| `preflight_pioneer_delivery(...)` | Validate a Pioneer delivery | `dict` |
| `execute_pioneer_delivery(...)` | Execute a Pioneer delivery | `dict` |

## 5.2 `preflight_transfer()`

```python
preflight_transfer(
    source_id,
    destination_id,
    item_id,
    quantity,
    properties=None,
    local_output_slot=None
)
```

Validates the source and destination without executing the transfer.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `source_id` | `str` | Yes | Source equipment ID |
| `destination_id` | `str` | Yes | Destination equipment ID |
| `item_id` | `str` | Yes | Item ID |
| `quantity` | `int` | Yes | Positive transfer quantity |
| `properties` | `dict` / `None` | No | Exact item properties |
| `local_output_slot` | Slot / `None` | No | Local Charger OutputSlot when the source is a Battery Charger |

**Return:** `dict`

A successful preflight returns:

```python
{
    "success": True,
    "status": "ready",
    "message": "Transfer preflight completed",
    "source_id": "warehouse_1",
    "destination_id": "warehouse_2",
    "source_type": "warehouse",
    "destination_type": "warehouse",
    "item_id": "iron_ingot",
    "properties": None,
    "quantity": 100,
    "source_count": 200,
    "destination_count": 0,
    "destination_space": 500
}
```

The returned fields include the source count, destination count, and available destination space when provided by the selected adapters.

## 5.3 `execute_transfer()`

```python
execute_transfer(
    source_id,
    destination_id,
    item_id,
    quantity,
    properties=None,
    local_input_slot=None,
    local_output_slot=None
)
```

Validates and executes the requested transfer.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `source_id` | `str` | Yes | Source equipment ID |
| `destination_id` | `str` | Yes | Destination equipment ID |
| `item_id` | `str` | Yes | Item ID |
| `quantity` | `int` | Yes | Positive transfer quantity |
| `properties` | `dict` / `None` | No | Exact item properties |
| `local_input_slot` | Slot / `None` | No | Local Charger InputSlot for Warehouse-to-Charger transfers |
| `local_output_slot` | Slot / `None` | No | Local Charger OutputSlot for Charger-to-Warehouse transfers |

Example:

```python
result = execute_transfer(
    "warehouse_1",
    "warehouse_2",
    "iron_ingot",
    100
)

if result["success"]:
    print("TRANSFER COMPLETED")
else:
    print("TRANSFER FAILED:", result["status"])
```

## 5.4 Transfer Result

The result is a dictionary containing:

| Field | Description |
|---|---|
| `success` | Whether the transfer was accepted as successful |
| `status` | Transfer result status |
| `message` | Result description |
| `source_id` | Source equipment ID |
| `destination_id` | Destination equipment ID |
| `source_type` | Resolved source adapter type |
| `destination_type` | Resolved destination adapter type |
| `item_id` | Item ID |
| `properties` | Item properties |
| `requested` | Requested quantity |
| `moved` | Quantity reported as moved |
| `transfer_status` | Status returned by the underlying transfer API |
| `transfer_message` | Message returned by the underlying transfer API |
| `transfer_error` | Exception details, if any |
| `transfer_verified` | Whether the transfer API result passed verification |
| `inventory_delta_verification` | Whether inventory-delta verification was performed |
| `shipment_verification_pending` | Whether Supply Dock shipment verification remains pending |
| `review_required` | Whether manual review is required |

### Completion Status

| Status | Meaning |
|---|---|
| `completed` | Full transfer confirmed by the transfer API |
| `accepted` | Supply Dock transfer accepted; shipment verification is pending |
| `ready` | Preflight validation succeeded |
| `partial_or_unverified` | Full movement was not confirmed |

Other failure statuses identify the validation or execution stage that failed.

Examples include:

- `invalid_quantity`
- `invalid_request`
- `same_endpoint`
- `source_missing`
- `destination_missing`
- `unsupported_source`
- `unsupported_destination`
- `unsupported_transfer_route`
- `insufficient_stock`
- `destination_insufficient_space`
- `local_input_required`
- `local_output_required`
- `component_error`
- `partial_or_unverified`

The exact status depends on the failure condition.

### Verification Rules

A transfer is considered verified only when:

1. No transfer exception occurred.
2. The underlying transfer status is `"ok"`.
3. The reported `moved` value is an integer.
4. The reported quantity equals the requested quantity.

**Important:**

The current implementation verifies movement using the transfer API result. It does not independently verify source and destination inventory deltas.

For Supply Dock transfers, the result is `accepted` rather than `completed`, because final shipment verification is handled separately.

## 5.5 Pioneer Delivery Helpers

### `preflight_pioneer_delivery()`

```python
preflight_pioneer_delivery(
    equipment_id,
    item_id,
    quantity,
    pioneer_id="pioneer_1",
    properties=None
)
```

Convenience wrapper around `preflight_transfer()` using a Pioneer as the source.

### `execute_pioneer_delivery()`

```python
execute_pioneer_delivery(
    equipment_id,
    item_id,
    quantity,
    pioneer_id="pioneer_1",
    properties=None
)
```

Convenience wrapper around `execute_transfer()` using a Pioneer as the source.

---

# 6. Pioneer Integration

**Module:** `storage.integrations.pioneer`  
**File:** `storage/integrations/pioneer.py`  
**Version:** v1.1

Pioneer Integration delivers cargo from a Pioneer vehicle to allocated storage equipment at a specified outpost.

It performs:

1. Pioneer lookup and status validation.
2. Cargo inspection.
3. Exact item-variant grouping.
4. Cargo revalidation.
5. Destination allocation.
6. Destination revalidation.
7. Transfer execution.
8. Transfer result verification.

## 6.1 API Reference

| Function | Description | Return |
|---|---|---|
| `deliver_cargo(outpost_id, pioneer_id="pioneer_1")` | Deliver all Pioneer cargo to the specified outpost | `dict` |

## 6.2 `deliver_cargo()`

```python
deliver_cargo(
    outpost_id,
    pioneer_id="pioneer_1"
)
```

Delivers all available cargo variants to suitable storage equipment at the target outpost.

**Arguments:**

| Argument | Type | Required | Description |
|---|---|---|---|
| `outpost_id` | `str` | Yes | Destination outpost ID |
| `pioneer_id` | `str` | No | Pioneer vehicle ID; defaults to `"pioneer_1"` |

**Return:** `dict`

Example:

```python
from storage.integrations.pioneer import deliver_cargo

result = deliver_cargo("outpost_1")

if result["success"]:
    print("DELIVERY COMPLETED")
else:
    print("DELIVERY FAILED:", result["status"])
```

### Result Structure

The result contains:

| Field | Description |
|---|---|
| `success` | Whether delivery completed successfully |
| `status` | Delivery result status |
| `message` | Result description |
| `pioneer_id` | Pioneer vehicle ID |
| `items` | Per-variant delivery results |

Each item result contains:

| Field | Description |
|---|---|
| `item_id` | Item ID |
| `properties` | Exact item properties |
| `quantity` | Cargo quantity |
| `equipment_id` | Selected destination equipment |
| `transfer` | Transfer Executor result |

### Delivery Behavior

- The Pioneer must be in `"idle"` status.
- Empty cargo returns success with status `"empty"`.
- Cargo variants are grouped by item ID and exact properties.
- Cargo quantity is revalidated before transfer.
- Destination capacity is checked before transfer.
- Destination allocation is repeated immediately before execution.
- Transfer execution stops when a transfer fails or cannot be verified.
- Remaining cargo is not automatically retried by this integration.

The function does not automatically retry failed deliveries.

---

# 7. Equipment Registry

**Module:** `storage.core.registry`  
**File:** `storage/core/registry.py`  
**Version:** v1.0

The Equipment Registry maintains the equipment types recognized by the inventory scanner.

## 7.1 API Reference

| Function | Description | Return |
|---|---|---|
| `register_equipment_type(equipment_type, scanner, transfer_source=False)` | Register an equipment type and its scanner | `bool` |
| `get_equipment_types()` | Get registered equipment types | `list` |
| `get_equipment_scanner(equipment_type)` | Get a registered scanner | Callable / `None` |
| `is_transfer_source(equipment_type)` | Check whether a type is registered as a transfer source | `bool` |
| `get_transfer_source_types()` | Get registered transfer source types | `list` |
| `get_equipment_registry()` | Get a copy of the equipment registry | `dict` |

### `register_equipment_type()`

```python
register_equipment_type(
    equipment_type,
    scanner,
    transfer_source=False
)
```

Registers an equipment type.

**Arguments:**

| Argument | Type | Description |
|---|---|---|
| `equipment_type` | `str` | Equipment type identifier |
| `scanner` | Callable | Equipment scanning function |
| `transfer_source` | `bool` | Whether the type is registered as a transfer source |

Raises `ValueError` when the equipment type is invalid, the scanner is not callable, the flag is not a boolean, or the type is already registered.

### Current Default Registrations

The current scanner module registers:

| Equipment Type | Scanner | Transfer Source |
|---|---|---|
| `storage_bin` | `scan_storage_bin` | No |
| `warehouse` | `scan_warehouse` | Yes |

Registration occurs when the scanner module is imported.

---

# 8. Operational Constraints

## 8.1 Read-Only Inventory Queries

Inventory Query API functions do not modify item quantities or equipment state.

## 8.2 No Reservation System

The current Storage Manager does not implement inventory or destination reservations.

Destination allocation is advisory and does not lock capacity.

Concurrent transfers or other operations may change inventory after allocation.

## 8.3 Exact Item Properties

Item variants are distinguished by exact property values.

When transferring property-bearing items, provide the correct `properties` argument.

Do not combine different property variants into a single transfer request.

## 8.4 Outpost Scope

Outpost inventory queries and destination allocation operate on the specified outpost.

Global Inventory queries aggregate across all physical outposts and Nocturna Inventory.

The home outpost's aggregate inventory includes Nocturna Inventory.

## 8.5 Transfer Verification

The Transfer Executor verifies the underlying transfer API result.

It does not perform independent source and destination inventory-delta verification.

Supply Dock transfers require separate shipment verification after acceptance.

## 8.6 Battery Charger Access

Battery Charger transfers are restricted to Warehouse connections.

The Charger script must provide its own local InputSlot or OutputSlot.

Remote scripts cannot directly operate another Charger’s local slots through this integration.

## 8.7 Water Pumps

Water Pumps are not included in the current inventory snapshot equipment list.

Their salt output and water production must be accessed through the Water Pump API rather than the Storage Manager inventory query API.

---

# 9. Import Reference

## Inventory Query

```python
from storage.core.query import (
    get_inventory_snapshot,
    get_global_inventory,
    get_global_count,
    get_outpost_inventory,
    get_outpost_counts,
    get_equipment_inventory,
    get_equipment_count,
    get_nocturna_inventory,
    get_nocturna_count,
    check_requirements,
    has_item,
    get_missing_count,
    get_inventory_report,
)
```

## Destination Manager

```python
from storage.core.destinations import (
    get_destinations,
    get_destination,
)
```

## Transfer Executor

```python
from storage.logistics.transfer import (
    preflight_transfer,
    execute_transfer,
    preflight_pioneer_delivery,
    execute_pioneer_delivery,
)
```

## Pioneer Integration

```python
from storage.integrations.pioneer import (
    deliver_cargo,
)
```

## Equipment Registry

```python
from storage.core.registry import (
    register_equipment_type,
    get_equipment_types,
    get_equipment_scanner,
    is_transfer_source,
    get_transfer_source_types,
    get_equipment_registry,
)
```

---

# 10. Example Workflows

## 10.1 Query Multiple Outpost Items

```python
from storage.core.query import (
    get_inventory_snapshot,
    get_outpost_counts,
)

snapshot = get_inventory_snapshot()

if snapshot["success"]:

    counts = get_outpost_counts(
        "outpost_1",
        [
            "iron_ingot",
            "glass",
            "silicon"
        ],
        snapshot
    )

    print(counts)
```

## 10.2 Check Production Materials

```python
from storage.core.query import (
    get_inventory_snapshot,
    check_requirements,
)

snapshot = get_inventory_snapshot()

result = check_requirements(
    "outpost_1",
    {
        "iron_ingot": 100,
        "glass": 200,
        "silicon": 50
    },
    snapshot
)

if not result["success"]:
    print("CHECK ERROR:", result["error"])

elif result["all_satisfied"]:
    print("MATERIALS READY")

else:
    for item_id, count in result["missing"].items():

        if count > 0:
            print(item_id, "MISSING:", count)
```

## 10.3 Allocate Storage Destinations

```python
from storage.core.destinations import get_destinations

result = get_destinations(
    "outpost_1",
    [
        {
            "item_id": "iron_ingot",
            "quantity": 100,
            "properties": None
        }
    ]
)

if result["success"]:

    for item in result["items"]:

        for destination in item["destinations"]:

            print(
                item["item_id"],
                destination["equipment_id"],
                destination["quantity"]
            )
```

## 10.4 Execute a Warehouse Transfer

```python
from storage.logistics.transfer import execute_transfer

result = execute_transfer(
    "warehouse_1",
    "warehouse_2",
    "iron_ingot",
    100
)

if result["success"]:
    print("TRANSFER COMPLETED")
else:
    print("TRANSFER FAILED:", result["status"])
```

## 10.5 Deliver Pioneer Cargo

```python
from storage.integrations.pioneer import deliver_cargo

result = deliver_cargo(
    "outpost_1",
    "pioneer_1"
)

if result["success"]:
    print("DELIVERY COMPLETED")
else:
    print("DELIVERY FAILED:", result["status"])
```

---

# 11. Internal Implementation Notes

The following functions are implementation details rather than primary application-facing APIs:

- `scan_inventory()` in `storage.core.inventory`
- `scan_equipment()` in `storage.core.scanners`
- `build_equipment_master()` in `storage.core.equipment`
- Adapter-specific validation and transfer methods
- Destination normalization and allocation helpers
- Pioneer cargo inspection and revalidation helpers

Applications should normally use the public APIs documented in this specification.

---

# 12. Current Limitations and Future Work

| Area | Current State |
|---|---|
| Inventory queries | Read-only |
| Global and outpost inventory | Supported |
| Physical storage equipment | Warehouse and Storage Bin |
| Nocturna Inventory | Supported |
| Item property variants | Preserved |
| Destination allocation | Supported; no reservations |
| Transfer execution | Supported through equipment adapters |
| Transfer verification | Transfer API result only |
| Supply Dock shipment verification | Pending after transfer acceptance |
| Battery Charger transfers | Warehouse connections only; local slots required |
| Pioneer cargo delivery | Supported |
| Water Pump inventory scanning | Not supported by the current inventory snapshot |
| Reservation system | Not implemented |

**Future consideration:** Add Water Pump-specific inventory monitoring only if a unified inventory view is required. Water Pump salt output and fluid production remain separate from the current physical storage inventory model.