"""Board selector data and board-default application.

Pure model helpers, independent of Qt.  A board is applied only on an explicit
user request; nothing here runs automatically.  Board pad data must cite the
board vendor's documentation; unknown connections are left out, not guessed.
"""
from copy import deepcopy

import pin_interaction as pi

BOARDS = {
    'FRDM-A-S32K344': {
        'device': 'S32K344',
        'title': 'FRDM Automotive S32K344 development board',
        'source': 'NXP UM12406 Rev. 2.0 (27 Feb 2026), FRDM-A-S32K344 user manual, '
                  'Table 1 (MCU pin usage) and Table 15 (user RGB LED)',
        'url': 'https://www.nxp.com/design/design-center/development-boards-and-designs/FRDM-A-S32K344',
        # Board-level facts only.  The crystal frequency is not stated in UM12406,
        # so the clock plan is left untouched.
        'gpio': (
            ('PTA29', 'Output', 'RGBLED0_RED'),
            ('PTA30', 'Output', 'RGBLED0_GREEN'),
            ('PTA31', 'Output', 'RGBLED0_BLUE'),
            ('PTB26', 'Input', 'SW2'),
            ('PTB19', 'Input', 'SW3'),
        ),
        # (peripheral, mode, ((pad, route signal, label), ...))
        'peripherals': (
            ('LPUART6', 'Asynchronous', (('PTA15', 'LPUART6_RX', 'DEBUG_UART_RX'),
                                         ('PTA16', 'LPUART6_TX', 'DEBUG_UART_TX'))),
            ('CAN0', 'CAN / CAN FD', (('PTA6', 'CAN0_RX', 'CAN0_PHY_RX'),
                                      ('PTA7', 'CAN0_TX', 'CAN0_PHY_TX'))),
        ),
        # Labelled only: ADC channel enablement is a user decision.
        'labels': (('PTA9', 'POTENTIOMETER'),),
    },
}


def names(device=None):
    return sorted(name for name, board in BOARDS.items() if device in (None, board['device']))


def _route(project, pad, signal):
    name = pad + '_' + signal
    if name not in project.db.routes:
        raise ValueError('%s: route %s is not in the %s database' % (pad, signal, project.device))
    return name


def _gpio_route(project, pad):
    for title, route, direction in pi.route_choices(project, pad):
        if direction is not None:
            return route
    raise ValueError(pad + ': no GPIO route in the device database')


def plan(project, board_name, peripherals=False):
    """Return the list of (pad, action) the board would apply, without applying it."""
    board = BOARDS[board_name]
    actions = []
    for pad, direction, label in board['gpio']:
        actions.append((pad, 'GPIO %s, label %s' % (direction, label)))
    for per, mode, pads in board['peripherals']:
        for pad, signal, label in pads:
            actions.append((pad, ('%s (%s mode %s), label %s' % (signal, per, mode, label))
                            if peripherals else 'label %s (pin left free)' % label))
    for pad, label in board['labels']:
        actions.append((pad, 'label %s (pin left free)' % label))
    return actions


def apply(project, board_name, peripherals=False):
    """Apply board pin defaults to ``project`` atomically.

    GPIO pads (LEDs, buttons) are assigned with their direction and labelled.
    Board peripheral pads are labelled; with ``peripherals=True`` the peripheral
    mode is also enabled on exactly the board pads.  Pads already used by a
    different function are an error: the board never moves existing routes.
    """
    board = BOARDS[board_name]
    if project.device != board['device']:
        raise ValueError('%s uses %s; the project targets %s'
                         % (board_name, board['device'], project.device))
    state = deepcopy((project.assignments, project.labels, project.locked,
                      project.pin_options, project.modes, project.params))
    try:
        for pad, direction, label in board['gpio']:
            route = _gpio_route(project, pad)
            current = project.assignments.get(pad)
            if current and current != route:
                raise ValueError('%s is already used by %s' % (pad, current))
            pi.assign_choice(project, pad, route, direction)
            project.labels[pad] = label
        for per, mode, pads in board['peripherals']:
            for pad, signal, label in pads:
                route = _route(project, pad, signal)
                current = project.assignments.get(pad)
                if current and current != route:
                    raise ValueError('%s is already used by %s' % (pad, current))
                project.labels[pad] = label
                if peripherals:
                    pi.assign_choice(project, pad, route)
            if peripherals:
                expected = {pad: _route(project, pad, signal) for pad, signal, _ in pads}
                project.set_mode(per, mode)
                if any(project.assignments.get(pad) != route for pad, route in expected.items()):
                    raise ValueError(per + ': board pins could not be kept')
                if project.missing(per):
                    raise ValueError(per + ': missing ' + ', '.join(project.missing(per)))
        for pad, label in board['labels']:
            project.labels[pad] = label
        if project.issues():
            raise ValueError('; '.join(pad + ': ' + message for pad, message in project.issues()))
    except Exception:
        (project.assignments, project.labels, project.locked,
         project.pin_options, project.modes, project.params) = state
        raise
    project.project_settings['board'] = board_name
    return plan(project, board_name, peripherals)
