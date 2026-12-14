export function updateBrowserTab(projectName: string | undefined, working: boolean): () => void {
  const previousTitle = document.title;
  document.title = projectName ? `signal tower | ${projectName}` : "signal tower";
  const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  const previousIcon = icon?.href;
  let timer: ReturnType<typeof setInterval> | undefined;

  if (working && icon) {
    let frame = 0;
    const animate = () => {
      const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#11141a"/><circle cx="16" cy="16" r="12" fill="none" stroke="#d4ff5c" stroke-width="3" stroke-dasharray="20 56" transform="rotate(${frame * 30} 16 16)"/><path d="m11 12 4 4-4 4m7 0h4" stroke="#d4ff5c" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
      icon.href = `data:image/svg+xml,${encodeURIComponent(svg)}`;
      frame = (frame + 1) % 12;
    };
    animate();
    timer = setInterval(animate, 100);
  }

  return () => {
    if (timer !== undefined) clearInterval(timer);
    if (icon && previousIcon !== undefined) icon.href = previousIcon;
    document.title = previousTitle;
  };
}
