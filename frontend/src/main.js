import { mount } from 'svelte'
import './app.css'
import App from './App.svelte'
import { initNative } from './lib/native.js'

const app = mount(App, {
  target: document.getElementById('app'),
})

initNative()

export default app
