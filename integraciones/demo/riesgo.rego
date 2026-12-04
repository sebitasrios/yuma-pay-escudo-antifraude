package yumapay

riesgo := {"correlacion_id": input.correlacion_id, "nivel": "alto"} if {
    input.monto_cop >= 100000
} else := {"correlacion_id": input.correlacion_id, "nivel": "bajo"} if {
    input.monto_cop > 0
}
