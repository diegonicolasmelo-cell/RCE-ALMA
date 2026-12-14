# Probar la huella o Face ID en tu teléfono

Para un iPhone y un Android, 10 minutos cada uno. Usa **tu** teléfono, no uno compartido. La función tiene que estar encendida
(`servidor/despliegue/GUION.md`, «Huella o Face ID verificados por el servidor»).

## Antes

- Abre `https://kaptus.kaironda.com/app/`. En la página de GitHub no aparece.
- iPhone: en Safari y, después, en la app agregada a la pantalla de inicio. Android: en Chrome.
- Ten a mano tu correo y tu contraseña.

## Activarla

1. Entra con tu correo y contraseña. Aparece «¿Entrar con Face ID en cada turno?» (en Android, «con tu huella»).
2. Marca «Este teléfono es solo mío» y toca «Activar». El teléfono te pide la cara o la huella.
3. Entras a la app. En «Mi cuenta» aparece este teléfono en la lista.

## Entrar con ella

1. «Mi cuenta» → «Cerrar sesión».
2. Arriba aparece «Entrar con Face ID» (o «con huella») con tu nombre. Tócalo y confirma.
3. Entras directo, sin escribir la contraseña.

## Lo que hay que mirar

| Prueba | Debe pasar |
|---|---|
| Tocar el botón y cancelar | Vuelve al ingreso, sin mensaje de error |
| Entrar con la contraseña | Sigue funcionando igual |
| Modo avión y tocar el botón | «Sin señal: no se puede abrir el turno.» |
| Dejar la app abierta hasta las 09:00 o las 21:00 | Pide volver a entrar y ofrece tu huella; lo que tenías abierto sigue ahí |
| «Mi cuenta» → «Quitar» | Desaparece el botón; se entra con la contraseña |
| Activarla, cambiar la contraseña con «Olvidé mi contraseña» y usar la huella | No entra: pide la contraseña y ofrece activarla de nuevo |
| iPhone: activarla en Safari y después en la app instalada | La reconoce o pide tocar «Activar» otra vez; no queda repetida en la lista |
| iPhone con iCloud: abrir la app en otro iPhone tuyo | Puede servir ahí también; en «Mi cuenta» lo avisa |
| Android: desbloquear con el PIN de pantalla en vez de la huella | También entra: por eso no se usa en teléfonos compartidos |
| Borrar la app y volver a instalarla | Se entra con la contraseña y se activa de nuevo |

Si algo sale distinto, anota el teléfono, la hora y el texto que salió. No hace falta mandar la contraseña ni datos de pacientes.
