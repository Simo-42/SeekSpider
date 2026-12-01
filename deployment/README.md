# Accès privé à SeekSpider par Tailscale

Le conteneur `seekspider-tailscale` relaie l’interface et son API vers `seekspider-ui` sur le réseau Docker `seekspider-net`. Son port hôte est lié à `127.0.0.1`. Tailscale Serve ajoute l’identité du compte à chaque requête HTTPS. Le relais exige le compte configuré et vérifie l’origine exacte des requêtes qui modifient l’état.

Sur l’hôte Windows, depuis la racine du dépôt, remplissez les deux valeurs avec votre compte Tailscale et votre adresse HTTPS. Gardez ces valeurs dans la configuration locale.

```powershell
$env:SEEKSPIDER_TAILSCALE_USER = 'account@example.net'
$env:SEEKSPIDER_ORIGIN = 'https://machine.tailnet.ts.net:8443'
$folder = Join-Path (Get-Location).Path 'deployment'
docker run -d --name seekspider-tailscale --network seekspider-net `
  --restart unless-stopped --publish 127.0.0.1:8766:8766 --read-only `
  --cap-drop=ALL --security-opt=no-new-privileges --user 65534:65534 `
  --mount "type=bind,source=$folder,target=/gateway,readonly" `
  --env SEEKSPIDER_TAILSCALE_USER --env SEEKSPIDER_ORIGIN `
  --entrypoint python seekspider-run /gateway/tailscale_proxy.py
tailscale serve --bg --https=8443 http://127.0.0.1:8766
```

Depuis un appareil connecté au compte autorisé, vérifiez la page, `/health` et `/api/state` à la même adresse HTTPS. Gardez la route en Serve privé. Pour retirer uniquement cette route, utilisez `tailscale serve --https=8443 off`.

Serve reprend après redémarrage de Tailscale. Le relais et `seekspider-ui` reprennent quand Docker Desktop démarre. Sous Windows, activez le démarrage de Docker Desktop à l’ouverture de session.

Le bouton **Installer l’app** ouvre l’installation du navigateur quand elle est proposée, ou affiche les étapes adaptées à l’appareil. Sur iPhone, ouvrez la page dans Safari puis **Partager → Sur l’écran d’accueil**. Sur Android, ouvrez le menu de Chrome puis **Ajouter à l’écran d’accueil**. L’appareil doit rester connecté à Tailscale avec le compte autorisé.
