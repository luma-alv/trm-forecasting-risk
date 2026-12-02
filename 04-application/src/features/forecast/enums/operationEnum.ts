export const OPERATION_ENUM = {
  import: 'Importo: pago en dólares',
  export: 'Exporto: recibo dólares',
} as const;

export type OperationType = keyof typeof OPERATION_ENUM;

export const OPERATION_ENUM_OPTIONS = Object.entries(OPERATION_ENUM).map(([value, label]) => ({
  value: value as OperationType,
  label,
}));

export const getOperationLabel = (value: string): string => {
  return OPERATION_ENUM_OPTIONS.find((option) => option.value === value)?.label ?? (value || '-');
};
