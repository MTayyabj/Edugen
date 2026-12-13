function getGoogleIOSUrlScheme() {
  const clientId = process.env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID || '';
  const suffix = '.apps.googleusercontent.com';
  if (!clientId.endsWith(suffix)) return 'com.googleusercontent.apps.unconfigured';
  return `com.googleusercontent.apps.${clientId.slice(0, -suffix.length)}`;
}

module.exports = ({ config }) => ({
  ...config,
  plugins: [
    ...(config.plugins || []),
    [
      '@react-native-google-signin/google-signin',
      { iosUrlScheme: getGoogleIOSUrlScheme() },
    ],
  ],
});
