import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';
import { en } from './app/idioma';

if (en) {
  document.documentElement.lang = 'en';
  document.title = 'Hardware store — online shop';
}

bootstrapApplication(App, appConfig)
  .catch((err) => console.error(err));
