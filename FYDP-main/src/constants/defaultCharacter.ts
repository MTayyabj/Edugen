import { CharacterConfig } from '../types/auth';

/** Neutral first-run character preset; profile customization is persisted by the API. */
export const defaultCharacter: CharacterConfig = {
  characterId: 'lumi_default',
  outfit: 'outfit_default',
  accessory: 'none',
  background: 'bg_default',
  expression: 'happy',
};
