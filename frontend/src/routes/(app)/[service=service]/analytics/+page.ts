import { redirect } from '@sveltejs/kit';

/** Analytics became the service's Overview; old links and bookmarks land there. */
export function load({ params, url }) {
	redirect(307, `/${params.service}${url.search}`);
}
