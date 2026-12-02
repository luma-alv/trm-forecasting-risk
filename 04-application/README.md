# 04-application · Pulso TRM

Aplicación web (Vue 3 + TypeScript + Vite + Chart.js) para importadores y exportadores. Sigue las
reglas de frontend de Labsoft Gait (`labsoft-gait/.claude/rules/frontend/`): estructura por
features, `BaseService` con una sola instancia de axios, `PageHeader` y textos en español. Se sale
de la escala de grises de Labsoft a propósito: verde cuando el dólar sube (o el cliente gana), rojo
cuando baja (o pierde), y un verde azulado de marca para las acciones (`main.css`). No tiene login: la API es
pública y de solo lectura.

Solo habla con `03-serving` por HTTP en `/api/` (`VITE_API_URL`). No calcula nada del modelo: dibuja
lo que devuelve la API.

## Pantallas

- **Inicio** (`/`): qué hace la aplicación.
- **Planear operación** (`/pronostico/`): el cliente elige importación o exportación, el monto en
  USD y cuántos días hábiles puede esperar. Es un tablero:
  - **Indicadores:** TRM de hoy, rango a N días, forward a N días, volatilidad y probabilidad de
    que suba o baje.
  - **Gráfico principal:** velas del rango probable de la TRM por día, con el forward (puntos).
  - **Panel de decisión:** el día recomendado y las estrategias comparadas frente a pagar o
    recibir hoy (liquidar mañana, fraccionar, esperar al último día, forward y orden a precio
    objetivo): ganancia esperada, peor y mejor caso (5 % y 95 %) y probabilidad de ganar. Viene
    de `strategies` en `/api/settlement` y de `/api/target`.
  - **Paneles:** escenarios simulados, probabilidad de que cada día sea el mejor, riesgo de
    esperar, precio objetivo, mercado hoy (petróleo, Nasdaq, monedas de la región) e historia
    semanal.
  - **Detalle día a día:** tabla plegable con TRM esperada, rango y forward.

## Estructura

```text
src/
├── app/          App.vue · main.ts · router.ts
├── assets/       main.css
├── shared/       components/PageHeader.vue · services/BaseService.ts · utils/{Date,Number}FormatUtil.ts
└── features/
    ├── home/     routes/router.ts · views/HomeView.vue
    └── forecast/ components/ (velas, mejor día, ganancia) · enums/ · interfaces/ · routes/
                  services/ForecastService.ts · utils/ · views/ForecastIndexView.vue
```

Diferencias con Labsoft: sin `auth` ni Pinia (no hay login) y sin `ConfirmDeleteModal` (no se
borra nada).

## Cómo correrla

Con Docker, desde la raíz del repo: `docker compose up --build` y abrir http://localhost:8090.

En desarrollo (con la API en :8000; Vite redirige `/api` a ella):

```bash
npm ci
npm run dev
```

Revisiones antes de un commit:

```bash
npm run lint
npm run type-check
npm run build-only
npx prettier --check src/
```
