const root = document.querySelector('#site');
try {
  if (location.pathname === '/app' || location.pathname === '/app/') {
    const {workspace} = await import('./workspace.js');
    workspace(root);
  } else {
    const {landing} = await import('./landing.js');
    landing(root);
  }
} catch (error) {
  console.error(error);
  root.innerHTML = '<main id="main"><p>Unsheet could not load this view. Check that the server is running.</p><button type="button">Retry</button></main>';
  root.querySelector('button').addEventListener('click',()=>location.reload());
}

document.querySelector('.skip').addEventListener('click', event => {
  event.preventDefault();
  const main=document.querySelector('#main');
  main?.setAttribute('tabindex','-1');
  main?.focus();
});
