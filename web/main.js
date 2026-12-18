import {landing} from './landing.js';
import {workspace} from './workspace.js';

const root = document.querySelector('#site');
if (location.pathname === '/app' || location.pathname === '/app/') {
  workspace(root);
} else {
  landing(root);
}

document.querySelector('.skip').addEventListener('click', event => {
  event.preventDefault();
  const main=document.querySelector('#main');
  main?.setAttribute('tabindex','-1');
  main?.focus();
});
