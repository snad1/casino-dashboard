<script lang="ts">
	import { navigating } from '$app/state';
</script>

{#if navigating.to}
	<div
		role="progressbar"
		aria-label="Loading the page"
		class="fixed inset-x-0 top-0 z-50 h-0.5 overflow-hidden bg-accent-soft"
	>
		<div class="nav-progress h-full w-1/3 bg-accent"></div>
	</div>
{/if}

<style>
	.nav-progress {
		animation: slide 1s var(--motion-ease) infinite;
	}
	@keyframes slide {
		from {
			transform: translateX(-100%);
		}
		to {
			transform: translateX(300%);
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.nav-progress {
			animation: none;
			width: 100%;
		}
	}
</style>
