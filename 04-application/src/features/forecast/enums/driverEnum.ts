export const DRIVER_ENUM = {
  DCOILBRENTEU: 'Petróleo Brent',
  NASDAQCOM: 'Nasdaq',
  DTWEXBGS: 'Dólar global',
  VIXCLS: 'Miedo del mercado (VIX)',
  DGS10: 'Bono EE. UU. 10 años',
  DEXMXUS: 'Dólar vs. peso mexicano',
  DEXBZUS: 'Dólar vs. real brasileño',
} as const;

export type DriverType = keyof typeof DRIVER_ENUM;

export const DRIVER_ENUM_OPTIONS = Object.entries(DRIVER_ENUM).map(([value, label]) => ({
  value: value as DriverType,
  label,
}));

export const getDriverLabel = (value: string): string => {
  return DRIVER_ENUM_OPTIONS.find((option) => option.value === value)?.label ?? (value || '-');
};
