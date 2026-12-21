@rem Minimal Gradle wrapper launcher (Windows).
@rem Requires gradle\wrapper\gradle-wrapper.jar - generate it with Android Studio
@rem or "gradle wrapper --gradle-version 8.7". Not committed to this repo.
@if "%DEBUG%"=="" @echo off
setlocal
set APP_HOME=%~dp0
set CLASSPATH=%APP_HOME%gradle\wrapper\gradle-wrapper.jar
if not exist "%CLASSPATH%" (
  echo ERROR: %CLASSPATH% not found. Generate it with Android Studio or "gradle wrapper --gradle-version 8.7". 1>&2
  exit /b 1
)
if defined JAVA_HOME (set JAVA_EXE=%JAVA_HOME%\bin\java.exe) else (set JAVA_EXE=java.exe)
"%JAVA_EXE%" %JAVA_OPTS% %GRADLE_OPTS% "-Dorg.gradle.appname=gradlew" -classpath "%CLASSPATH%" org.gradle.wrapper.GradleWrapperMain %*
exit /b %ERRORLEVEL%
