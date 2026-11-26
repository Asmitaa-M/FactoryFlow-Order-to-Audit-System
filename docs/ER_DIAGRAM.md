# Entity-relationship diagram

34 tables, generated from the SQLAlchemy models. `created_by` / `updated_by` links to `users` and the timestamp
columns are omitted for readability.

```mermaid
erDiagram
    roles ||--o{ users : "role_id"
    users |o--o{ audit_logs : "user_id"
    users |o--o{ customers : "salesman_id"
    units_of_measure ||--o{ items : "base_uom"
    items ||--o| packaging_materials : "item_id"
    customers ||--o{ payments : "customer_id"
    items ||--o| products : "item_id"
    suppliers ||--o{ purchases : "supplier_id"
    items ||--o| raw_materials : "item_id"
    customers ||--o{ sales_orders : "customer_id"
    users ||--o{ sales_orders : "salesman_id"
    users |o--o{ sales_orders : "approved_by"
    items ||--o{ stock_adjustments : "item_id"
    items ||--o{ stock_movements : "item_id"
    units_of_measure ||--o{ stock_movements : "uom"
    items |o--o{ unit_conversions : "item_id"
    units_of_measure ||--o{ unit_conversions : "from_uom"
    units_of_measure ||--o{ unit_conversions : "to_uom"
    products ||--o{ bom_headers : "product_id"
    sales_orders ||--o{ invoices : "order_id"
    customers ||--o{ invoices : "customer_id"
    products ||--o{ product_price_lists : "product_id"
    purchases ||--o{ purchase_items : "purchase_id"
    items ||--o{ purchase_items : "item_id"
    units_of_measure ||--o{ purchase_items : "uom"
    sales_orders ||--o{ sales_order_items : "order_id"
    products ||--o{ sales_order_items : "product_id"
    bom_headers ||--o{ bom_items : "bom_id"
    items ||--o{ bom_items : "item_id"
    invoices ||--o{ dispatches : "invoice_id"
    invoices ||--o{ invoice_items : "invoice_id"
    sales_order_items ||--o{ invoice_items : "order_item_id"
    products ||--o{ invoice_items : "product_id"
    units_of_measure ||--o{ invoice_items : "uom"
    payments ||--o{ payment_allocations : "payment_id"
    invoices ||--o{ payment_allocations : "invoice_id"
    products ||--o{ production_runs : "product_id"
    bom_headers ||--o{ production_runs : "bom_id"
    users ||--o{ production_runs : "supervisor_id"
    purchase_items ||--o{ purchase_returns : "purchase_item_id"
    invoices ||--o{ credit_notes : "invoice_id"
    invoice_items ||--o{ credit_notes : "invoice_item_id"
    dispatches ||--o{ dispatch_items : "dispatch_id"
    invoice_items ||--o{ dispatch_items : "invoice_item_id"
    products ||--o{ dispatch_items : "product_id"
    production_runs ||--o{ overhead_entries : "run_id"
    production_runs ||--o{ production_material_issues : "run_id"
    items ||--o{ production_material_issues : "item_id"
    production_runs ||--o{ production_outputs : "run_id"
    production_runs ||--o{ production_wastage : "run_id"
    items ||--o{ production_wastage : "item_id"
    document_sequences {
        varchar doc_type PK
        varchar financial_year PK
        integer last_number
    }
    roles {
        integer id PK
        varchar name
    }
    units_of_measure {
        varchar code PK
        varchar name
        varchar dimension
    }
    users {
        integer id PK
        varchar username
        varchar full_name
        varchar password_hash
        integer role_id FK
        boolean is_active
    }
    audit_logs {
        integer id PK
        integer user_id FK
        varchar action
        varchar entity_type
        integer entity_id
        jsonb old_values
        jsonb new_values
    }
    customers {
        integer id PK
        varchar code
        varchar name
        varchar customer_type
        varchar address
        varchar state
        varchar state_code
        varchar gstin
        varchar phone
        integer payment_terms_days
        integer salesman_id FK
        boolean is_active
    }
    items {
        integer id PK
        varchar code
        varchar name
        varchar item_type
        varchar base_uom FK
        numeric reorder_level
        numeric qty_on_hand
        numeric stock_value
        numeric avg_cost
        boolean is_active
    }
    suppliers {
        integer id PK
        varchar code
        varchar name
        varchar address
        varchar state
        varchar gstin
        varchar phone
        boolean is_active
    }
    packaging_materials {
        integer item_id PK
        varchar hsn_code
    }
    payments {
        integer id PK
        varchar payment_number
        integer customer_id FK
        date payment_date
        varchar mode
        varchar reference_number
        numeric amount
        varchar client_request_id
    }
    products {
        integer item_id PK
        varchar hsn_code
        varchar pack_size
    }
    purchases {
        integer id PK
        varchar purchase_number
        integer supplier_id FK
        varchar supplier_invoice_no
        date purchase_date
        numeric taxable_amount
        numeric tax_amount
        numeric total_amount
        varchar client_request_id
    }
    raw_materials {
        integer item_id PK
        varchar hsn_code
    }
    sales_orders {
        integer id PK
        varchar order_number
        integer customer_id FK
        integer salesman_id FK
        varchar status
        date order_date
        numeric subtotal
        varchar notes
        varchar rejection_reason
        datetime approved_at
        integer approved_by FK
        varchar client_request_id
        integer version
    }
    stock_adjustments {
        integer id PK
        varchar adjustment_number
        varchar kind
        integer item_id FK
        numeric quantity
        numeric unit_cost
        varchar reason
        date adjustment_date
    }
    stock_movements {
        integer id PK
        integer item_id FK
        varchar movement_type
        numeric quantity
        varchar uom FK
        numeric unit_cost
        numeric value
        numeric balance_after
        numeric avg_cost_after
        varchar source_type
        integer source_id
        integer source_line_id
        varchar source_number
        varchar batch_number
        date movement_date
    }
    unit_conversions {
        integer id PK
        integer item_id FK
        varchar from_uom FK
        varchar to_uom FK
        numeric factor
    }
    bom_headers {
        integer id PK
        integer product_id FK
        integer version
        numeric batch_output_qty
        numeric expected_yield_pct
        date effective_from
        boolean is_active
    }
    invoices {
        integer id PK
        varchar invoice_number
        varchar financial_year
        date invoice_date
        date due_date
        integer order_id FK
        integer customer_id FK
        varchar customer_name
        varchar customer_address
        varchar customer_gstin
        varchar place_of_supply
        varchar place_of_supply_code
        boolean is_interstate
        numeric taxable_amount
        numeric cgst_amount
        numeric sgst_amount
        numeric igst_amount
        numeric total_amount
        integer payment_terms_days
        varchar status
        datetime cancelled_at
        varchar cancel_reason
    }
    product_price_lists {
        integer id PK
        integer product_id FK
        varchar customer_type
        numeric price
        date effective_from
    }
    purchase_items {
        integer id PK
        integer purchase_id FK
        integer item_id FK
        numeric quantity
        varchar uom FK
        numeric rate
        numeric base_quantity
        numeric base_rate
        numeric tax_rate_pct
        numeric taxable_amount
        numeric tax_amount
    }
    sales_order_items {
        integer id PK
        integer order_id FK
        integer product_id FK
        numeric quantity
        numeric rate
        numeric amount
        numeric dispatched_qty
    }
    bom_items {
        integer id PK
        integer bom_id FK
        integer item_id FK
        numeric quantity
        numeric standard_rate
        boolean one_per_output
    }
    dispatches {
        integer id PK
        varchar dispatch_number
        integer invoice_id FK
        date dispatch_date
        varchar vehicle_number
        varchar client_request_id
    }
    invoice_items {
        integer id PK
        integer invoice_id FK
        integer order_item_id FK
        integer product_id FK
        varchar description
        varchar hsn_code
        numeric quantity
        varchar uom FK
        numeric rate
        numeric gst_rate_pct
        numeric taxable_amount
        numeric cgst_amount
        numeric sgst_amount
        numeric igst_amount
        numeric total_amount
    }
    payment_allocations {
        integer id PK
        integer payment_id FK
        integer invoice_id FK
        numeric amount
    }
    production_runs {
        integer id PK
        varchar run_number
        integer product_id FK
        integer bom_id FK
        numeric batch_size
        numeric expected_output
        date production_date
        integer supervisor_id FK
        numeric tolerance_pct
        numeric material_cost
        numeric packaging_cost
        numeric labour_cost
        numeric utility_cost
        numeric other_cost
        numeric total_cost
        numeric cost_per_unit
        varchar notes
        varchar client_request_id
    }
    purchase_returns {
        integer id PK
        varchar return_number
        integer purchase_item_id FK
        numeric base_quantity
        date return_date
        varchar reason
    }
    credit_notes {
        integer id PK
        varchar credit_note_number
        varchar financial_year
        date note_date
        integer invoice_id FK
        integer invoice_item_id FK
        numeric quantity
        boolean restocked
        varchar reason
        numeric taxable_amount
        numeric cgst_amount
        numeric sgst_amount
        numeric igst_amount
        numeric total_amount
        numeric cost_amount
    }
    dispatch_items {
        integer id PK
        integer dispatch_id FK
        integer invoice_item_id FK
        integer product_id FK
        numeric quantity
        numeric unit_cost
        numeric cost_amount
    }
    overhead_entries {
        integer id PK
        integer run_id FK
        varchar category
        varchar description
        numeric amount
        date entry_date
    }
    production_material_issues {
        integer id PK
        integer run_id FK
        integer item_id FK
        numeric planned_qty
        numeric actual_qty
        numeric damaged_qty
        numeric unit_cost
        numeric cost
        numeric variance_pct
        boolean flagged
    }
    production_outputs {
        integer id PK
        integer run_id FK
        numeric good_qty
        numeric yield_variance_pct
        boolean flagged
        varchar batch_number
    }
    production_wastage {
        integer id PK
        integer run_id FK
        varchar wastage_type
        integer item_id FK
        numeric quantity
    }
```

## Relationships

**Items (supertype).** `items` holds everything that can be stocked, with its unit and cached balance.
`products`, `raw_materials` and `packaging_materials` are one-to-one subtypes. This gives `stock_movements`,
`bom_items` and `purchase_items` one real foreign key, whatever the category.

**Masters.** `roles` 1-N `users`. A salesman (user) 1-N `customers`. `units_of_measure` and `unit_conversions`
(product-specific when `item_id` is set, global when NULL). `product_price_lists` are effective-dated.

**Stock.** `stock_movements` is the append-only ledger. `source_type` + `source_id` + `source_line_id` point to the
posting document (stock adjustment, purchase, purchase return, production run, dispatch, credit note). This is a
polymorphic reference, so it is enforced by the posting service and a unique constraint rather than a foreign key.

**Purchasing.** `suppliers` 1-N `purchases` 1-N `purchase_items` 1-N `purchase_returns`.

**Production.** `bom_headers` (versioned; one active per product) 1-N `bom_items`. `production_runs` records the BOM
version used and has many `production_material_issues` (planned, used, damaged, rate, variance), exactly one
`production_outputs`, many `production_wastage` and many `overhead_entries`.

**Sales.** `sales_orders` 1-N `sales_order_items`. An order has at most one POSTED `invoices` row (cancelled ones are
kept). `invoices` 1-N `invoice_items`, 1-N `dispatches` 1-N `dispatch_items`, 1-N `credit_notes`.
`payments` N-M `invoices` through `payment_allocations`.

**Control.** `document_sequences` gives gap-free numbers per document type and financial year. `audit_logs` is
append-only.

Tables beyond the 30 requested: `purchase_returns`, `stock_adjustments`, `document_sequences`, and `items`
(the supertype).
