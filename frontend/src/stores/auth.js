import { defineStore } from 'pinia'
import api from '../api'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('token') || '',
    displayName: localStorage.getItem('displayName') || '',
    roles: JSON.parse(localStorage.getItem('roles') || '[]'),
  }),
  getters: {
    isLoggedIn: (s) => !!s.token,
    isBuyer: (s) => s.roles.includes('BUYER') || s.roles.includes('ADMIN'),
    isCostAdmin: (s) => s.roles.includes('COST_ADMIN') || s.roles.includes('ADMIN'),
  },
  actions: {
    async login(username, password) {
      const form = new URLSearchParams()
      form.append('username', username)
      form.append('password', password)
      const { data } = await api.post('/auth/login', form)
      this.token = data.access_token
      this.displayName = data.display_name
      this.roles = data.roles
      localStorage.setItem('token', data.access_token)
      localStorage.setItem('displayName', data.display_name)
      localStorage.setItem('roles', JSON.stringify(data.roles))
    },
    logout() {
      this.token = ''
      this.displayName = ''
      this.roles = []
      localStorage.removeItem('token')
      localStorage.removeItem('displayName')
      localStorage.removeItem('roles')
    },
  },
})
