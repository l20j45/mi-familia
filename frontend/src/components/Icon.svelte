<script>
  import { iconComponent } from '../lib/icons.js';

  let { name = '', size = 16, strokeWidth = 1.5 } = $props();

  const Cmp = $derived(iconComponent(name));
</script>

<span class="ico" aria-hidden="true"><Cmp {size} {strokeWidth} /></span>

<style>
  .ico {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    vertical-align: -0.15em;
  }
</style>
