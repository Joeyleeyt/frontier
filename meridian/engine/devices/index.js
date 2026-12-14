// MERIDIAN device registry. A device module exports {z, create(beat, ctx)} and create() returns {draw(g, t, P), prepare?(t, P)}.
import * as fill from './fill.js';
import * as dim from './dim.js';
import * as label from './label.js';
import * as chip from './chip.js';
import * as ring from './ring.js';
import * as route from './route.js';
import * as icon from './icon.js';
import * as photo from './photo.js';
import * as counter from './counter.js';
import * as xout from './xout.js';
import * as progress from './progress.js';
import * as split from './split.js';
import * as chapter from './chapter.js';
import * as ghost from './ghost.js';
import * as caption from './caption.js';
import * as swarm from './swarm.js';
import * as measure from './measure.js';
import * as board from './board.js';
import * as stream from './stream.js';

export const DEVICES = { fill, dim, label, chip, ring, route, icon, photo, counter, xout, progress, split, chapter, ghost, caption, swarm, measure, board, stream };
