<script setup lang="ts">
// external libraries imports
import { onMounted, ref } from 'vue';
import { RouterLink, RouterView, useRoute } from 'vue-router';

// reactive variables
const sidebarOpen = ref(true);

// constants
const SMALL_SCREEN_BREAKPOINT = 768;
const route = useRoute();

// on mounted
onMounted(() => {
  // the menu starts closed on small screens and follows later resizes
  const mediaQuery = window.matchMedia(`(max-width: ${SMALL_SCREEN_BREAKPOINT - 1}px)`);
  sidebarOpen.value = !mediaQuery.matches;
  mediaQuery.addEventListener('change', () => {
    sidebarOpen.value = !mediaQuery.matches;
  });
  window.addEventListener('keydown', closeSidebarOnEscape);
});

// functions
function toggleSidebar() {
  sidebarOpen.value = !sidebarOpen.value;
}

function closeSidebarOnSmallScreen() {
  if (window.innerWidth < SMALL_SCREEN_BREAKPOINT) {
    sidebarOpen.value = false;
  }
}

function closeSidebarOnEscape(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    closeSidebarOnSmallScreen();
  }
}

function getNavLinkClass(active: boolean): string {
  return active ? 'bg-brand-gradient shadow-sm' : 'bg-transparent text-secondary hover-bg-light';
}
</script>

<template>
  <div class="bg-light min-vh-100">
    <div class="d-flex min-vh-100">
      <!-- sidebar -->
      <aside
        id="app-sidebar"
        class="sidebar position-fixed h-100 d-flex flex-column border-end bg-white sidebar-transition"
        :class="{ 'sidebar-closed': !sidebarOpen }"
        :inert="!sidebarOpen"
      >
        <div
          class="d-flex align-items-center justify-content-between px-4 border-bottom sidebar-header"
        >
          <div class="d-flex align-items-center gap-3">
            <span
              class="logo-box d-flex align-items-center justify-content-center rounded bg-brand-gradient"
              aria-hidden="true"
            >
              <i class="fas fa-chart-line"></i>
            </span>
            <span class="h5 mb-0 fw-bold tracking-tight text-body">Pulso TRM</span>
          </div>
          <button
            type="button"
            class="btn btn-link p-0 d-md-none text-body text-decoration-none"
            aria-label="Cerrar menú"
            @click="toggleSidebar"
          >
            <i class="fas fa-times" aria-hidden="true"></i>
          </button>
        </div>

        <nav class="flex-grow-1 p-3 overflow-y-auto" aria-label="Menú principal">
          <div class="d-grid gap-1">
            <RouterLink
              :to="{ name: 'home' }"
              class="nav-btn d-flex align-items-center gap-3 rounded-3 px-3 py-2 text-decoration-none"
              :class="getNavLinkClass(route.name === 'home')"
              @click="closeSidebarOnSmallScreen"
            >
              <i class="fas fa-home" aria-hidden="true"></i>
              <span class="small fw-medium">Inicio</span>
            </RouterLink>
            <RouterLink
              :to="{ name: 'forecast.index' }"
              class="nav-btn d-flex align-items-center gap-3 rounded-3 px-3 py-2 text-decoration-none"
              :class="getNavLinkClass(String(route.name).startsWith('forecast.'))"
              @click="closeSidebarOnSmallScreen"
            >
              <i class="fas fa-chart-line" aria-hidden="true"></i>
              <span class="small fw-medium">Planear operación</span>
            </RouterLink>
          </div>
        </nav>

        <div class="p-4 border-top mt-auto">
          <p class="text-uppercase text-muted mb-1 sidebar-footer-label">Desarrollado por:</p>
          <p class="small fw-medium text-secondary mb-0">GitHug</p>
          <p class="text-muted mb-0 sidebar-footer-copy">EAFIT © 2026</p>
        </div>
      </aside>

      <!-- backdrop: closes the menu on small screens -->
      <div
        v-if="sidebarOpen"
        class="sidebar-backdrop d-md-none"
        aria-hidden="true"
        @click="toggleSidebar"
      ></div>

      <!-- main content area -->
      <div
        class="flex-grow-1 d-flex flex-column main-content main-content-transition"
        :class="{ 'main-content-expanded': !sidebarOpen }"
      >
        <header
          class="sticky-top header-bar d-flex align-items-center gap-3 border-bottom bg-white px-3 px-md-4"
        >
          <button
            type="button"
            class="btn btn-light rounded-3 p-2 d-flex align-items-center justify-content-center"
            aria-label="Mostrar u ocultar menú"
            aria-controls="app-sidebar"
            :aria-expanded="sidebarOpen"
            @click="toggleSidebar"
          >
            <i class="fas fa-bars" aria-hidden="true"></i>
          </button>
          <RouterLink :to="{ name: 'home' }" class="brand text-decoration-none">
            <span class="h6 mb-0 fw-bold tracking-tight text-body"
              >Pulso TRM
              <span class="fw-normal text-secondary d-none d-sm-inline"
                >· el mejor día para cambiar tus dólares</span
              ></span
            >
          </RouterLink>
        </header>

        <main class="flex-grow-1">
          <RouterView />
        </main>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sidebar {
  width: 280px;
  z-index: 1040;
}

.sidebar-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1035;
  background-color: rgba(var(--bs-black-rgb), 0.35);
}

.sidebar-transition {
  transition: transform 0.25s ease-in-out;
}

.sidebar-closed {
  transform: translateX(-100%);
}

.sidebar-header,
.header-bar {
  height: 64px;
}

.header-bar {
  z-index: 3;
}

.logo-box {
  width: 32px;
  height: 32px;
  font-size: 0.9rem;
}

.nav-btn {
  transition: all 0.2s ease;
}

.sidebar-footer-label,
.sidebar-footer-copy {
  font-size: 10px;
}

.sidebar-footer-label {
  font-weight: 600;
  letter-spacing: 0.1em;
}

.brand {
  padding: 0;
  min-width: 0;
}

.main-content {
  min-width: 0;
  margin-left: 0;
  transition: margin-left 0.25s ease-in-out;
}

@media (min-width: 768px) {
  .main-content {
    margin-left: 280px;
  }

  .main-content-transition.main-content-expanded {
    margin-left: 0;
  }
}
</style>
