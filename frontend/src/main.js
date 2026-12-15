import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import Desk from './views/Desk.vue'
import './style.css'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/inbox/:id(\\d+)?', name: 'inbox', component: Desk },
    { path: '/orders/:code?', name: 'orders', component: () => import('./views/Orders.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/inbox' },
  ],
})
createApp(App).use(createPinia()).use(router).mount('#app')
